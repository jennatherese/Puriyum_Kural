"""
Evaluation on SIMULATED voices (not patient data). Writes data/eval_results.json.

For each simulated speaker and language it teaches the personal recogniser n clips per
sentence (clips 0..n-1) and tests ONLY on held-out clips that were never taught.
It also measures Whisper (generic, open-source) on the same test clips, two ways:
  open   : transcript matches the target sentence (fuzzy >= 0.8)
  closed : the known sentence nearest to the transcript is the right one
Every number written here is measured in this run. Nothing is hard-coded.

CLI:  python -m backend.run_eval [--quick]
"""
import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, List, Optional

from . import intent, voices
from .baseline_recogniser import get_baseline_recogniser
from .recogniser import PersonalRecogniser

SPEAKERS = {"A": "mild", "B": "moderate", "C": "severe"}
LANGS = ["english", "tamil", "hindi"]
N_LIST = [1, 3, 5]
TEST_VARIANTS = [4, 5, 6, 7]
OPEN_THRESHOLD = 0.8


def _pct(correct: int, total: int) -> Optional[float]:
    return round(100.0 * correct / total, 1) if total else None


def run(data_dir: Path = Path("data"), quick: bool = False, progress: Optional[Callable] = None,
        recogniser: Optional[PersonalRecogniser] = None, baseline=None, speakers=None, langs=None) -> Dict:
    recogniser = recogniser or PersonalRecogniser()
    baseline = baseline or get_baseline_recogniser()
    speakers = speakers or (["B"] if quick else list(SPEAKERS))
    langs = langs or LANGS
    test_variants = TEST_VARIANTS[:2] if quick else TEST_VARIANTS
    root = Path(data_dir) / "test_voices"
    sids = intent.PHRASE_IDS
    say = progress or (lambda stage, frac: None)

    say("Preparing simulated voices", 0.02)
    voices.seed_from_image(root)
    voices.ensure_many(root, speakers, langs, sids, workers=3)

    whisper_ok = baseline.load()
    cells: List[Dict] = []
    total_steps = len(speakers) * len(langs)
    step = 0
    for spk in speakers:
        for lang in langs:
            step += 1
            say(f"Speaker {spk} / {lang}", 0.05 + 0.9 * (step - 1) / total_steps)

            def feats(sid, v):
                return recogniser._features_for(voices.clip_path(root, spk, sid, lang, v))

            tests = [(sid, v) for sid in sids for v in test_variants]
            w_open = w_closed = 0
            if whisper_ok:
                for sid, v in tests:
                    text = baseline.transcribe(voices.clip_path(root, spk, sid, lang, v), lang).get("text", "")
                    if intent.similarity(text, intent.sentence_text(sid, lang)) >= OPEN_THRESHOLD:
                        w_open += 1
                    if intent.closest_sentence(text, lang)["label"] == sid:
                        w_closed += 1
            for n in N_LIST:
                examples = [{"phrase_label": sid, "features": feats(sid, v), "weight": 1.0}
                            for sid in sids for v in range(n)]
                correct = 0
                for sid, v in tests:
                    res = recogniser.recognize_features(feats(sid, v), examples)
                    if res.get("top_prediction") == sid:
                        correct += 1
                cells.append({
                    "speaker": spk, "severity": SPEAKERS[spk], "language": lang, "n_taught": n,
                    "tests": len(tests), "personal_correct": correct,
                    "personal_pct": _pct(correct, len(tests)),
                    "whisper_open_pct": _pct(w_open, len(tests)) if whisper_ok else None,
                    "whisper_closed_pct": _pct(w_closed, len(tests)) if whisper_ok else None,
                })

    def avg(key, rows):
        vals = [r[key] for r in rows if r[key] is not None]
        return round(sum(vals) / len(vals), 1) if vals else None

    summary = []
    for n in N_LIST:
        rows = [c for c in cells if c["n_taught"] == n]
        summary.append({"n_taught": n, "personal_pct": avg("personal_pct", rows),
                        "whisper_open_pct": avg("whisper_open_pct", rows),
                        "whisper_closed_pct": avg("whisper_closed_pct", rows)})
    out = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "simulated_voices": True,
        "quick_run": quick,
        "speakers": speakers, "languages": langs, "test_variants": test_variants,
        "sentences": len(sids), "chance_pct": round(100 / len(sids), 1),
        "whisper_model": getattr(__import__("backend.baseline_recogniser", fromlist=["x"]), "MODEL_SIZE"),
        "whisper_available": bool(whisper_ok),
        "cells": cells, "summary": summary,
        "notes": [
            "Voices are computer-generated and distorted. They are NOT patient recordings.",
            "Personal model = closed set of 12 known sentences. Whisper 'open' = any speech, so the "
            "fairer like-for-like column is 'Whisper + nearest known sentence'.",
            "Simulated speakers share one synthetic voice, so these numbers do not prove "
            "personalisation on real patients. Real validation is the pilot.",
        ],
    }
    Path(data_dir).mkdir(parents=True, exist_ok=True)
    (Path(data_dir) / "eval_results.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    say("Done", 1.0)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--data", default="data")
    a = ap.parse_args()
    t0 = time.time()
    r = run(Path(a.data), quick=a.quick, progress=lambda s, f: print(f"[{f:4.0%}] {s}"))
    print(json.dumps(r["summary"], indent=2), f"\n{time.time() - t0:.0f}s")
