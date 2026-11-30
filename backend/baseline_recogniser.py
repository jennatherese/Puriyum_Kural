"""
Generic speech-to-text baseline: open-source Whisper (faster-whisper, 'tiny').
Used (1) to show what a generic AI hears next to our personal model, and
(2) for free speech. It is optional: if the model cannot load, the app still works.
"""
import logging
import os
import threading
import time
from pathlib import Path
from typing import Dict, Optional

logger = logging.getLogger(__name__)

LANG_CODE = {"english": "en", "tamil": "ta", "hindi": "hi", "telugu": "te",
             "kannada": "kn", "malayalam": "ml", "bengali": "bn", "marathi": "mr"}
MODEL_SIZE = os.environ.get("WHISPER_MODEL", "tiny")
RETRY_AFTER_S = 120


class BaselineRecogniser:
    def __init__(self):
        self._model = None
        self._lock = threading.Lock()
        self._failed_at = 0.0
        self.error: Optional[str] = None

    @property
    def available(self) -> bool:
        return self._model is not None

    def load(self) -> bool:
        """Load the model once. A failed load is not retried for a while."""
        if self._model is not None:
            return True
        with self._lock:
            if self._model is not None:
                return True
            if self._failed_at and time.time() - self._failed_at < RETRY_AFTER_S:
                return False
            try:
                from faster_whisper import WhisperModel
                self._model = WhisperModel(MODEL_SIZE, device="cpu", compute_type="int8")
                self.error = None
                logger.info("Whisper '%s' loaded", MODEL_SIZE)
            except Exception as e:  # no internet / model missing
                self._failed_at = time.time()
                self.error = str(e)[:200]
                logger.warning("Whisper unavailable: %s", e)
            return self._model is not None

    def transcribe(self, path, language: str = "english") -> Dict:
        if not self.load():
            return {"available": False, "text": "", "error": self.error}
        try:
            segments, _ = self._model.transcribe(
                str(path), language=LANG_CODE.get(language, "en"), beam_size=1,
                vad_filter=True, vad_parameters={"min_silence_duration_ms": 700},
                condition_on_previous_text=False, no_speech_threshold=0.6)
            text = " ".join(s.text.strip() for s in segments).strip()
            return {"available": True, "text": text}
        except Exception as e:
            logger.warning("Whisper failed on %s: %s", Path(path).name, e)
            return {"available": True, "text": "", "error": str(e)[:200]}


_baseline = BaselineRecogniser()


def get_baseline_recogniser() -> BaselineRecogniser:
    return _baseline
