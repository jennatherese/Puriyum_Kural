"""
Personal speech recogniser: DTW on MFCC features + k-nearest-neighbour voting.

It learns one person's way of saying each sentence from a few confirmed examples.
Every confirmed recognition can be added as a new example (the learning loop).

Pure numpy/scipy; numba is used for speed when available (it ships with librosa).
"""
import logging
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
from scipy.spatial.distance import cdist

from .audio_processor import AudioProcessor
from .database import get_recordings_for_profile

logger = logging.getLogger(__name__)

K_NEIGHBOURS = 3
CONFIDENCE_HIGH_THRESHOLD = 0.75   # >= : "Did you mean X?"
CONFIDENCE_MID_THRESHOLD = 0.50    # >= : show top options
SAKOE_CHIBA_FRACTION = 0.25        # DTW band width as a fraction of sequence length
MAX_FRAMES = 150                   # frames kept per clip after subsampling


def _dtw_core(cost: np.ndarray, window: int) -> float:
    n1, n2 = cost.shape
    inf = np.inf
    dtw = np.full((n1 + 1, n2 + 1), inf)
    dtw[0, 0] = 0.0
    for i in range(1, n1 + 1):
        j_start = max(1, i - window)
        j_end = min(n2, i + window)
        for j in range(j_start, j_end + 1):
            a = dtw[i - 1, j]
            b = dtw[i, j - 1]
            c = dtw[i - 1, j - 1]
            m = a if a < b else b
            m = m if m < c else c
            dtw[i, j] = cost[i - 1, j - 1] + m
    return dtw[n1, n2]


try:  # optional speed-up
    from numba import njit
    _dtw_fast = njit(cache=False)(_dtw_core)
    _HAVE_NUMBA = True
except Exception:  # pragma: no cover
    _dtw_fast = _dtw_core
    _HAVE_NUMBA = False


def normalise_features(features: np.ndarray) -> np.ndarray:
    """Per-utterance mean/variance normalisation of (n_features, n_frames)."""
    mean = features.mean(axis=1, keepdims=True)
    std = features.std(axis=1, keepdims=True)
    std = np.where(std < 1e-8, 1.0, std)
    return (features - mean) / std


def prepare(features: np.ndarray) -> np.ndarray:
    """Normalise, subsample long clips, return (n_frames, n_features)."""
    f = normalise_features(features)
    if f.shape[1] > MAX_FRAMES:
        step = int(np.ceil(f.shape[1] / MAX_FRAMES))
        f = f[:, ::step]
    return np.ascontiguousarray(f.T)


def dtw_distance(seq1: np.ndarray, seq2: np.ndarray) -> float:
    """DTW distance (Sakoe-Chiba band) between (n_frames, n_features) arrays,
    normalised by path length."""
    n1, n2 = len(seq1), len(seq2)
    window = max(abs(n1 - n2) + 1, int(SAKOE_CHIBA_FRACTION * max(n1, n2)))
    cost = cdist(seq1, seq2, metric="euclidean")
    total = _dtw_fast(cost, window)
    if not np.isfinite(total):  # band too narrow: widen to full
        total = _dtw_fast(cost, max(n1, n2))
    return float(total / (n1 + n2))


class PersonalRecogniser:
    def __init__(self, audio_processor: Optional[AudioProcessor] = None):
        self.audio_processor = audio_processor or AudioProcessor()
        self.k = K_NEIGHBOURS
        self._cache: Dict[Tuple[str, float], np.ndarray] = {}

    # ---------- compatibility helpers (used by tests / scripts) ----------
    def compute_dtw_distance(self, features1: np.ndarray, features2: np.ndarray) -> float:
        """Distance between two (n_features, n_frames) feature arrays."""
        return dtw_distance(prepare(features1), prepare(features2))

    # ---------- core scoring ----------
    def score_labels(self, query: np.ndarray, examples: List[Dict]) -> List[Dict]:
        """
        query: (n_features, n_frames). examples: dicts with 'phrase_label', 'features'
        ((n_features, n_frames) or pre-prepared via 'seq'), optional 'weight' (0..1, recency).
        Returns labels ranked best-first with a calibrated confidence.
        """
        q = prepare(query)
        per_label = defaultdict(list)
        for ex in examples:
            seq = ex.get("seq")
            if seq is None:
                seq = prepare(ex["features"])
                ex["seq"] = seq
            d = dtw_distance(q, seq)
            w = max(float(ex.get("weight", 1.0)), 0.25)
            per_label[ex["phrase_label"]].append(d / w)
        if not per_label:
            return []

        scores = {}
        for label, ds in per_label.items():
            ds = sorted(ds)
            # mean of the best two examples: robust to one odd recording
            scores[label] = float(np.mean(ds[:2])) if len(ds) > 1 else float(ds[0])

        ranked = sorted(scores.items(), key=lambda kv: kv[1])
        best = max(ranked[0][1], 1e-6)
        tau = 0.07 * best
        raw = np.array([np.exp(-(s - best) / tau) for _, s in ranked])
        conf = raw / raw.sum()
        if len(ranked) < 2:
            # With a single known sentence everything "matches" it, so never claim certainty.
            conf = np.array([0.6])
        out = []
        for (label, s), c in zip(ranked, conf):
            out.append({"label": label, "confidence": float(c), "distance": float(s),
                        "vote_count": len(per_label[label])})
        return out

    @staticmethod
    def gate_for(top_conf: float) -> str:
        if top_conf >= CONFIDENCE_HIGH_THRESHOLD:
            return "high"
        if top_conf >= CONFIDENCE_MID_THRESHOLD:
            return "medium"
        return "low"

    def recognize_features(self, query: np.ndarray, examples: List[Dict]) -> Dict:
        ranked = self.score_labels(query, examples)
        if not ranked:
            return {"predictions": [], "gate": "low", "error": "No taught examples yet."}
        top = ranked[0]
        return {
            "predictions": ranked[:3],
            "gate": self.gate_for(top["confidence"]),
            "top_prediction": top["label"],
            "top_confidence": top["confidence"],
        }

    # ---------- profile based recognition (database) ----------
    def _features_for(self, path: Path) -> np.ndarray:
        key = (str(path), path.stat().st_mtime)
        feats = self._cache.get(key)
        if feats is None:
            feats = self.audio_processor.process_audio(path)
            self._cache[key] = feats
        return feats

    def load_examples(self, profile_id: int) -> List[Dict]:
        examples = []
        for rec in get_recordings_for_profile(profile_id):
            p = Path(rec["file_path"])
            if not p.exists():
                continue
            try:
                examples.append({"phrase_label": rec["phrase_label"],
                                 "features": self._features_for(p),
                                 "weight": rec["weight"]})
            except Exception as e:
                logger.warning(f"Skipping example {p}: {e}")
        return examples

    def recognize(self, audio_path: Path, profile_id: int) -> Dict:
        try:
            query = self.audio_processor.process_audio(Path(audio_path))
        except Exception as e:
            logger.error(f"Failed to process audio: {e}")
            return {"predictions": [], "gate": "low", "error": f"Could not read the recording: {e}"}
        examples = self.load_examples(profile_id)
        if not examples:
            return {"predictions": [], "gate": "low",
                    "error": "No learned examples yet. Use the demo profile or teach a few sentences."}
        return self.recognize_features(query, examples)
