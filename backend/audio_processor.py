"""
Audio processing pipeline for Puriyum Kural.
Decode (ffmpeg) -> 16 kHz mono -> noise reduction -> trim silence -> MFCC + deltas.
All processing happens locally.
"""
import logging
import subprocess
import tempfile
from pathlib import Path
from typing import Tuple

import librosa
import noisereduce as nr
import numpy as np
import soundfile as sf

logger = logging.getLogger(__name__)

TARGET_SAMPLE_RATE = 16000
N_MFCC = 13
MAX_DURATION = 8.0  # seconds; longer recordings are cut


class AudioProcessor:
    def __init__(self, sample_rate: int = TARGET_SAMPLE_RATE):
        self.sample_rate = sample_rate
        self.n_mfcc = N_MFCC

    def decode_audio(self, input_path: Path) -> Tuple[np.ndarray, int]:
        """Decode any audio file with ffmpeg to 16 kHz mono float samples."""
        tmp_path = None
        try:
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                tmp_path = tmp.name
            cmd = ["ffmpeg", "-nostdin", "-v", "error", "-i", str(input_path),
                   "-ar", str(self.sample_rate), "-ac", "1", "-f", "wav", "-y", tmp_path]
            subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
            audio, sr = sf.read(tmp_path)
            if audio.ndim > 1:
                audio = audio.mean(axis=1)
            max_len = int(MAX_DURATION * sr)
            return audio[:max_len], sr
        except subprocess.CalledProcessError as e:
            logger.error(f"FFmpeg conversion failed: {e.stderr.decode(errors='ignore')}")
            raise ValueError(f"Could not decode audio: {e}")
        finally:
            if tmp_path:
                Path(tmp_path).unlink(missing_ok=True)

    def reduce_noise(self, audio: np.ndarray, sr: int) -> np.ndarray:
        """Spectral-gating noise reduction. Falls back to the original audio on failure."""
        try:
            if len(audio) < int(sr * 0.2):
                return audio
            return nr.reduce_noise(y=audio, sr=sr, stationary=True, prop_decrease=0.8)
        except Exception as e:
            logger.warning(f"Noise reduction failed, using original audio: {e}")
            return audio

    def trim_silence(self, audio: np.ndarray, sr: int, top_db: int = 30) -> np.ndarray:
        try:
            trimmed, _ = librosa.effects.trim(audio, top_db=top_db)
            if len(trimmed) < sr * 0.1:
                return audio
            return trimmed
        except Exception as e:
            logger.warning(f"Silence trimming failed, using original audio: {e}")
            return audio

    def extract_mfcc(self, audio: np.ndarray, sr: int) -> np.ndarray:
        """MFCC + delta features, shape (26, n_frames)."""
        mfcc = librosa.feature.mfcc(y=audio, sr=sr, n_mfcc=self.n_mfcc, n_fft=512, hop_length=160)
        frames = mfcc.shape[1]
        width = 9 if frames >= 9 else (frames if frames % 2 == 1 else frames - 1)
        if width >= 3:
            delta = librosa.feature.delta(mfcc, width=width)
        else:
            delta = np.zeros_like(mfcc)
        return np.vstack([mfcc, delta])

    def process_audio(self, input_path: Path) -> np.ndarray:
        audio, sr = self.decode_audio(Path(input_path))
        audio = self.reduce_noise(audio, sr)
        audio = self.trim_silence(audio, sr)
        return self.extract_mfcc(audio, sr)

    def clean_audio(self, input_path: Path) -> Tuple[np.ndarray, int]:
        """Decode, denoise and trim; returns audio (for playback / transcription)."""
        audio, sr = self.decode_audio(Path(input_path))
        audio = self.reduce_noise(audio, sr)
        audio = self.trim_silence(audio, sr)
        return audio, sr

    def save_processed_audio(self, audio: np.ndarray, output_path: Path):
        output_path.parent.mkdir(parents=True, exist_ok=True)
        sf.write(output_path, audio, self.sample_rate)


def get_audio_duration_ms(file_path: Path) -> int:
    try:
        return int(librosa.get_duration(path=str(file_path)) * 1000)
    except Exception as e:
        logger.error(f"Could not get duration for {file_path}: {e}")
        return 0
