"""
SIMULATED test voices: locate, copy from the image seed, or generate with scripts/make_test_voices.py.
These are computer-generated voices, NOT patient data.
"""
import shutil
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Iterable, List

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "make_test_voices.py"
SEED = ROOT / "seed" / "test_voices"       # baked into the Docker image at build time
VARIANTS = 8
_locks = {}
_guard = threading.Lock()


def _lock(key):
    with _guard:
        return _locks.setdefault(key, threading.Lock())


def clip_path(root: Path, speaker: str, sid: str, lang: str, v: int) -> Path:
    return root / speaker / f"{sid}_{lang}_{v}.wav"


def is_complete(root: Path, speaker: str, lang: str, sids: List[str], variants: int = VARIANTS) -> bool:
    return all(clip_path(root, speaker, s, lang, v).exists() for s in sids for v in range(variants))


def seed_from_image(root: Path) -> int:
    """Copy pre-generated clips (made at image build) into the data folder."""
    n = 0
    if not SEED.exists():
        return 0
    for f in SEED.rglob("*.wav"):
        dst = root / f.relative_to(SEED)
        if not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, dst)
            n += 1
    return n


def ensure(root: Path, speaker: str, lang: str, sids: List[str], variants: int = VARIANTS) -> None:
    if is_complete(root, speaker, lang, sids, variants):
        return
    with _lock((str(root), speaker, lang)):
        if is_complete(root, speaker, lang, sids, variants):
            return
        subprocess.run(
            [sys.executable, str(SCRIPT), "--out", str(root), "--speakers", speaker,
             "--langs", lang, "--variants", str(variants)],
            check=True, capture_output=True)


def ensure_many(root: Path, speakers: Iterable[str], langs: Iterable[str], sids: List[str],
                workers: int = 3, variants: int = VARIANTS) -> None:
    jobs = [(s, l) for s in speakers for l in langs]
    with ThreadPoolExecutor(max_workers=workers) as ex:
        list(ex.map(lambda j: ensure(root, j[0], j[1], sids, variants), jobs))
