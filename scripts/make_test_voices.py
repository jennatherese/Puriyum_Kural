#!/usr/bin/env python3
"""
SIMULATED dysarthria-like test voices for Puriyum Kural.

!! These are computer-generated voices (espeak-ng) with an algorithmic distortion.
!! They are NOT patient recordings and are NOT clinically validated.
!! Use them only to test and demo the software.

Each simulated speaker (A mild, B moderate, C severe) keeps consistent traits
(speed, pitch, nasality, blur, tremor, breathiness) with small random variation
per take, so a personal model can learn "that person's" way of saying a sentence.

Usage:
  python scripts/make_test_voices.py                       # data/test_voices, all speakers, 3 languages
  python scripts/make_test_voices.py --langs english tamil --variants 8
  python scripts/make_test_voices.py --demo demo_voices    # also write friendly, playable demo files
"""
import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from math import gcd
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy import signal
from scipy.ndimage import gaussian_filter1d

SR = 16000
ROOT = Path(__file__).resolve().parent.parent
SENTENCES_JSON = ROOT / "backend" / "phrases.json"

ESPEAK_VOICE = {
    "english": "en", "tamil": "ta", "hindi": "hi", "telugu": "te",
    "kannada": "kn", "malayalam": "ml", "bengali": "bn", "marathi": "mr",
}

# Persistent traits per simulated speaker.
SPEAKERS = {
    "A": dict(label="mild", speed=128, pitch=44, gap=6, lowpass=4300, smear=1.2, nasal=0.25,
              breath=0.015, tremor_hz=4.5, tremor_depth=0.05, wobble=0.012, drop=0.10,
              fade=0.15, pauses=1, noise=0.004),
    "B": dict(label="moderate", speed=100, pitch=36, gap=12, lowpass=3300, smear=2.2, nasal=0.45,
              breath=0.03, tremor_hz=5.0, tremor_depth=0.12, wobble=0.026, drop=0.25,
              fade=0.25, pauses=2, noise=0.008),
    "C": dict(label="severe", speed=82, pitch=30, gap=20, lowpass=2700, smear=3.4, nasal=0.7,
              breath=0.05, tremor_hz=5.6, tremor_depth=0.2, wobble=0.04, drop=0.40,
              fade=0.35, pauses=3, noise=0.012),
}


def seed_for(*parts) -> int:
    return int(hashlib.md5("|".join(map(str, parts)).encode()).hexdigest()[:8], 16)


def synth(text: str, lang: str, speed: int, pitch: int, gap: int) -> np.ndarray:
    voice = ESPEAK_VOICE.get(lang, "en")
    with tempfile.TemporaryDirectory() as td:
        wav = Path(td) / "s.wav"
        subprocess.run(
            ["espeak-ng", "-v", voice, "-s", str(int(speed)), "-p", str(int(pitch)),
             "-g", str(int(gap)), "-w", str(wav), text],
            check=True, capture_output=True,
        )
        audio, sr = sf.read(wav)
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    if sr != SR:
        g = gcd(SR, sr)
        audio = signal.resample_poly(audio, SR // g, sr // g)
    return audio.astype(np.float64)


def smooth_noise(n: int, sigma_samples: float, rng) -> np.ndarray:
    x = gaussian_filter1d(rng.standard_normal(n), sigma_samples)
    return x / (np.std(x) + 1e-9)


def band(x, lo, hi, order=2):
    sos = signal.butter(order, [lo, hi], btype="band", fs=SR, output="sos")
    return signal.sosfilt(sos, x)


def distort(audio: np.ndarray, p: dict, rng) -> np.ndarray:
    x = audio / (np.max(np.abs(audio)) + 1e-9)
    n = len(x)

    # 1. Unstable pitch/timing: slowly varying playback rate (time warp).
    rate = 1.0 + p["wobble"] * smooth_noise(n, 0.12 * SR, rng)
    t_new = np.cumsum(rate)
    t_new = t_new / t_new[-1] * (n - 1)
    x = np.interp(np.arange(n), t_new, x)

    # 2. Imprecise consonants: smear high-frequency energy over time.
    f, _, Z = signal.stft(x, SR, nperseg=512, noverlap=384)
    mag, ph = np.abs(Z), np.angle(Z)
    for i, fr in enumerate(f):
        if fr > 1500:
            sigma = p["smear"] * (fr / 1500.0)
            mag[i] = gaussian_filter1d(mag[i], sigma)
    _, x = signal.istft(mag * np.exp(1j * ph), SR, nperseg=512, noverlap=384)
    x = x[:n] if len(x) >= n else np.pad(x, (0, n - len(x)))

    # 3. Narrower bandwidth (reduced articulation clarity).
    sos = signal.butter(4, p["lowpass"], btype="low", fs=SR, output="sos")
    x = signal.sosfilt(sos, x)

    # 4. Hypernasal colouring: boost ~250 Hz and ~2.4 kHz, dip ~700 Hz.
    x = x + p["nasal"] * band(x, 200, 340) + 0.4 * p["nasal"] * band(x, 2200, 2700) \
        - 0.4 * p["nasal"] * band(x, 550, 900)

    # 5. Tremor / strained amplitude modulation.
    tt = np.arange(len(x)) / SR
    hz = p["tremor_hz"] * (1 + 0.1 * rng.standard_normal())
    x = x * (1 + p["tremor_depth"] * np.sin(2 * np.pi * hz * tt + rng.uniform(0, 6.28)))

    # 6. Breathiness: high-passed noise that follows the speech envelope.
    env = gaussian_filter1d(np.abs(x), 0.02 * SR)
    sos_hp = signal.butter(2, 1200, btype="high", fs=SR, output="sos")
    x = x + p["breath"] * signal.sosfilt(sos_hp, rng.standard_normal(len(x))) * (env / (env.max() + 1e-9)) * 4

    # 7. Uneven pauses at low-energy points inside the sentence.
    env = gaussian_filter1d(np.abs(x), 0.03 * SR)
    lo, hi = int(len(x) * 0.25), int(len(x) * 0.75)
    for _ in range(p["pauses"]):
        if hi - lo < SR // 5:
            break
        seg = env[lo:hi]
        cand = np.argsort(seg)[: max(5, len(seg) // 50)]
        pos = lo + int(rng.choice(cand))
        gap = np.zeros(int(SR * rng.uniform(0.08, 0.28)))
        x = np.concatenate([x[:pos], gap, x[pos:]])
        env = np.concatenate([env[:pos], np.zeros(len(gap)), env[pos:]])
        hi = int(len(x) * 0.75)

    # 8. Sometimes the last syllable is shortened or lost.
    if rng.random() < p["drop"]:
        cut = int(len(x) * (1 - rng.uniform(0.10, 0.25)))
        x = x[:cut]
        fl = min(int(0.04 * SR), len(x) // 4)
        x[-fl:] *= np.linspace(1, 0, fl)

    # 9. Weakening volume across the sentence (fatigue / breath support).
    x = x * (1.0 - p["fade"] * np.linspace(0, 1, len(x)) ** 2)

    # 10. Light background noise, normalise.
    x = x + p["noise"] * rng.standard_normal(len(x))
    return (x / (np.max(np.abs(x)) + 1e-9) * 0.85).astype(np.float32)


def make_clip(speaker: str, lang: str, sid: str, text: str, variant: int) -> np.ndarray:
    p = SPEAKERS[speaker]
    rng = np.random.default_rng(seed_for(speaker, lang, sid, variant))
    jitter = lambda v, pct=0.06: v * (1 + rng.uniform(-pct, pct))
    base = synth(text, lang, jitter(p["speed"]), int(jitter(p["pitch"], 0.1)), int(p["gap"]))
    return distort(base, p, rng)


def main():
    ap = argparse.ArgumentParser(description="Generate SIMULATED dysarthria-like test voices")
    ap.add_argument("--out", default=str(ROOT / "data" / "test_voices"))
    ap.add_argument("--langs", nargs="+", default=["english", "tamil", "hindi"])
    ap.add_argument("--speakers", nargs="+", default=list(SPEAKERS))
    ap.add_argument("--variants", type=int, default=8)
    ap.add_argument("--demo", default=None, help="also write friendly demo files to this folder")
    args = ap.parse_args()

    data = json.loads(SENTENCES_JSON.read_text(encoding="utf-8"))
    out = Path(args.out)
    demo = Path(args.demo) if args.demo else None
    total = 0
    print("SIMULATED test voices: not patient data, not clinically validated.")
    for spk in args.speakers:
        (out / spk).mkdir(parents=True, exist_ok=True)
        for lang in args.langs:
            for i, sid in enumerate(data["phrases"], start=1):
                text = data["translations"][lang][sid]
                for v in range(args.variants):
                    path = out / spk / f"{sid}_{lang}_{v}.wav"
                    if not path.exists():
                        try:
                            clip = make_clip(spk, lang, sid, text, v)
                        except Exception as e:  # keep going
                            print(f"  skip {path.name}: {e}")
                            continue
                        sf.write(path, clip, SR, subtype="PCM_16")
                        total += 1
                    if demo is not None and v < 3:
                        d = demo / f"{lang}" / f"{spk}_{SPEAKERS[spk]['label']}"
                        d.mkdir(parents=True, exist_ok=True)
                        dst = d / f"SIMULATED_{i:02d}_{sid}_take{v + 1}.wav"
                        if not dst.exists():
                            dst.write_bytes(path.read_bytes())
            print(f"  speaker {spk} / {lang}: done")
    print(f"Generated {total} new files in {out}")


if __name__ == "__main__":
    sys.exit(main())
