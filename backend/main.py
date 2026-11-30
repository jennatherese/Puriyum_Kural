"""
Puriyum Kural - API + static frontend.

Flow: person speaks -> personal recogniser guesses -> person confirms -> meaning in plain
words -> spoken aloud or a SIMULATED call. Nothing happens before confirmation.
Every confirmed sentence becomes a new learned example (the learning loop).
"""
import logging
import os
import random
import shutil
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

import numpy as np
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import database as db
from . import intent, voices
from .baseline_recogniser import get_baseline_recogniser
from .recogniser import PersonalRecogniser

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("puriyum")

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("PK_DATA", "data"))
db.DB_PATH = DATA / "puriyum_kural.db"
VOICES = DATA / "test_voices"
PENDING = DATA / "pending"
RECORDINGS = DATA / "recordings"
EVAL_FILE = DATA / "eval_results.json"

DEMO_NAME = "Ravi (demo 2)"
DEMO_SPEAKER = "B"
DEMO_TEACH_VARIANTS = (0, 1, 2)       # taught examples
DEMO_TEST_VARIANTS = (4, 5, 6, 7)     # held-out clips, never taught
SILENCE_PEAK = 0.01

DEMO_CONTACTS = [
    ("meena", "Meena", "+91 90000 00001"),
    ("priya", "Priya", "+91 90000 00002"),
    ("arun", "Arun", "+91 90000 00003"),
    ("doctor", "Dr. Anand", "+91 90000 00004"),
    ("shop", "City Medical Shop", "+91 90000 00005"),
]

@asynccontextmanager
async def lifespan(_app):
    for d in (DATA, PENDING, RECORDINGS, VOICES):
        d.mkdir(parents=True, exist_ok=True)
    db.init_db()
    threading.Thread(target=_warm_up, daemon=True).start()
    yield


recogniser = PersonalRecogniser()
baseline = get_baseline_recogniser()
app = FastAPI(title="Puriyum Kural", version="1.0", lifespan=lifespan)
EVAL_STATE = {"status": "idle", "stage": "", "progress": 0.0, "error": ""}


# ---------- startup ----------
def _warm_up():
    try:
        from .recogniser import dtw_distance
        a = np.random.rand(30, 26)
        dtw_distance(a, a)  # compiles the numba DTW once
        for d in (DATA, PENDING, RECORDINGS, VOICES):
            d.mkdir(parents=True, exist_ok=True)
        n = voices.seed_from_image(VOICES)
        log.info("Seeded %d simulated clips from the image", n)
        voices.ensure_many(VOICES, [DEMO_SPEAKER], intent.LANGUAGES, intent.PHRASE_IDS)
    except Exception as e:
        log.warning("Warm-up (voices) problem: %s", e)
    baseline.load()




def _lang(language: str) -> str:
    if language not in intent.LANGUAGES:
        raise HTTPException(400, f"Language must be one of {intent.LANGUAGES}")
    return language


def _profile(profile_id: int) -> dict:
    p = db.get_profile(profile_id)
    if not p:
        raise HTTPException(404, "Profile not found")
    return p


def _seed_contacts(profile_id: int):
    for ctype, name, phone in DEMO_CONTACTS:
        db.save_contact(profile_id, ctype, name, phone)


# ---------- basic ----------
@app.get("/api/health")
def health():
    return {"status": "ok", "whisper_available": baseline.available, "whisper_error": baseline.error,
            "numba": __import__("backend.recogniser", fromlist=["x"])._HAVE_NUMBA}


@app.get("/api/phrases")
def phrases(language: str = "english", name: str = ""):
    return {"language": _lang(language), "phrases": [intent.describe(p, language, name) for p in intent.PHRASE_IDS]}


# ---------- profiles and contacts ----------
@app.post("/api/profiles/demo")
def demo_profile(language: str = Form("english")):
    """Pre-taught demo profile: simulated speaker B, 3 clips per sentence."""
    language = _lang(language)
    voices.ensure(VOICES, DEMO_SPEAKER, language, intent.PHRASE_IDS)
    prof = db.find_profile(DEMO_NAME, language)
    if prof:
        pid = prof["id"]
    else:
        pid = db.create_profile(DEMO_NAME, language)
        for sid in intent.PHRASE_IDS:
            for v in DEMO_TEACH_VARIANTS:
                src = voices.clip_path(VOICES, DEMO_SPEAKER, sid, language, v)
                db.save_recording(pid, sid, str(src), 0)
        _seed_contacts(pid)
    recogniser.load_examples(pid)  # warm the feature cache
    return {"profile": db.get_profile(pid), "contacts": db.get_contacts(pid), "simulated": True,
            "examples": db.count_recordings_per_phrase(pid)}


@app.post("/api/profiles/new")
def new_profile(name: str = Form("My voice"), language: str = Form("english")):
    """An empty profile: it learns only from what you confirm."""
    language = _lang(language)
    name = name.strip()[:40] or "My voice"
    pid = db.create_profile(name, language)
    _seed_contacts(pid)
    return {"profile": db.get_profile(pid), "contacts": db.get_contacts(pid), "simulated": False,
            "examples": {}}


@app.get("/api/profiles")
def profiles():
    return {"profiles": db.list_profiles()}


@app.get("/api/contacts")
def contacts(profile_id: int):
    _profile(profile_id)
    return {"contacts": db.get_contacts(profile_id)}


@app.post("/api/contacts")
def add_contact(profile_id: int = Form(...), contact_type: str = Form("other"),
                contact_name: str = Form(...), contact_phone: str = Form("")):
    _profile(profile_id)
    cid = db.save_contact(profile_id, contact_type, contact_name.strip()[:40], contact_phone.strip()[:20])
    return {"id": cid}


@app.delete("/api/contacts/{contact_id}")
def remove_contact(contact_id: int):
    if not db.delete_contact(contact_id):
        raise HTTPException(404, "Contact not found")
    return {"ok": True}


# ---------- simulated voice ----------
@app.get("/api/demo-clip")
def demo_clip(language: str = "english", phrase: Optional[str] = None):
    """A random HELD-OUT simulated clip (never taught). Header X-Phrase-Id says what it really says."""
    language = _lang(language)
    voices.ensure(VOICES, DEMO_SPEAKER, language, intent.PHRASE_IDS)
    sid = phrase if phrase in intent.PHRASE_IDS else random.choice(intent.PHRASE_IDS)
    v = random.choice(DEMO_TEST_VARIANTS)
    path = voices.clip_path(VOICES, DEMO_SPEAKER, sid, language, v)
    return FileResponse(path, media_type="audio/wav",
                        headers={"X-Phrase-Id": sid, "X-Simulated": "true",
                                 "Access-Control-Expose-Headers": "X-Phrase-Id, X-Simulated"})


# ---------- recognition ----------
def _ext(upload: UploadFile) -> str:
    name = (upload.filename or "").lower()
    for e in (".wav", ".webm", ".ogg", ".mp4", ".m4a", ".mp3"):
        if name.endswith(e):
            return e
    ct = (upload.content_type or "").lower()
    for key, e in (("wav", ".wav"), ("webm", ".webm"), ("ogg", ".ogg"), ("mp4", ".mp4"), ("mpeg", ".mp3")):
        if key in ct:
            return e
    return ".webm"


def _save_upload(upload: UploadFile, dest: Path) -> int:
    data = upload.file.read()
    if len(data) < 800:
        raise HTTPException(400, "The recording was empty. Please tap the button and speak again.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    return len(data)


def _pred_payload(p: dict, language: str, name: str = "") -> dict:
    d = intent.describe(p["label"], language, name)
    d.update({"confidence": round(p["confidence"], 3), "distance": round(p["distance"], 3)})
    return d


GENERIC_MIN = 0.62  # Whisper transcript must be this close to a known sentence to be trusted


@app.post("/api/recognize")
def recognize(profile_id: int = Form(...), audio: UploadFile = File(...)):
    """Voice in, meaning out. Personal model first; generic Whisper as a safety net; else free speech."""
    prof = _profile(profile_id)
    language, pname = prof["language"], prof["name"]
    tmp = PENDING / f"incoming_{int(time.time() * 1000)}_{random.randint(0, 9999)}{_ext(audio)}"
    _save_upload(audio, tmp)
    try:
        ap = recogniser.audio_processor
        clean, sr = ap.clean_audio(tmp)
    except Exception as e:
        tmp.unlink(missing_ok=True)
        raise HTTPException(400, f"Could not read the recording: {e}")
    if len(clean) < sr * 0.15 or float(np.max(np.abs(clean))) < SILENCE_PEAK:
        tmp.unlink(missing_ok=True)
        return {"status": "no_speech", "message": "I could not hear anything."}

    examples = recogniser.load_examples(profile_id)
    result = recogniser.recognize_features(ap.extract_mfcc(clean, sr), examples) if examples else None
    base = baseline.transcribe(tmp, language)
    text = base.get("text", "")
    base_info = {"available": base.get("available", False), "text": text}
    near = intent.closest_sentence(text, language) if text else {"label": None, "similarity": 0.0}
    if text and near["label"]:
        base_info["nearest_known"], base_info["nearest_similarity"] = near["label"], round(near["similarity"], 2)

    preds = [_pred_payload(p, language, pname) for p in (result or {}).get("predictions", [])]
    gate = (result or {}).get("gate", "low")
    source, status = None, "ok"
    if preds and gate == "high":
        source = "personal"
    elif near["label"] and near["similarity"] >= GENERIC_MIN:
        d = intent.describe(near["label"], language, pname)
        d.update({"confidence": round(near["similarity"], 3), "distance": 0.0})
        preds, gate, source = [d], "high", "generic"
    elif preds and gate == "medium":
        source = "personal"
    elif text:
        status = "free"
    else:
        status = "not_understood"

    top_label = preds[0]["label"] if status == "ok" else "unknown"
    top_conf = preds[0]["confidence"] if status == "ok" else 0.0
    hid = db.save_recognition(profile_id, top_label, top_conf, baseline_result=text)
    tmp.rename(PENDING / f"pending_{hid}{tmp.suffix}")
    out = {"status": status, "history_id": hid, "gate": gate, "source": source, "predictions": preds[:3],
           "baseline": base_info, "learned_examples": len(examples)}
    if status == "ok":
        top = preds[0]
        # Confident + not an emergency -> act straight away. Unclear or emergency -> ask first.
        out["action"] = "confirm" if (gate != "high" or top.get("always_confirm")) else "auto"
    elif status == "free":
        out["action"] = "free"
        out["transcript"] = text
    if status == "not_understood":
        out["message"] = "I could not understand that."
    return out


@app.post("/api/answer")
def answer(profile_id: int = Form(...), audio: UploadFile = File(...)):
    """A spoken yes/no after 'Is that right?'. Returns yes, no or unknown (the app then shows buttons)."""
    prof = _profile(profile_id)
    tmp = PENDING / f"ans_{int(time.time() * 1000)}{_ext(audio)}"
    _save_upload(audio, tmp)
    res, word = {}, None
    try:
        res = baseline.transcribe(tmp, prof["language"])
        word = intent.yes_no(res.get("text", "")) if res.get("available") else None
        if word is None:  # personal model: only trust a confident yes/no
            ap = recogniser.audio_processor
            clean, sr = ap.clean_audio(tmp)
            ex = recogniser.load_examples(profile_id)
            if ex and len(clean) >= sr * 0.15 and float(np.max(np.abs(clean))) >= SILENCE_PEAK:
                r = recogniser.recognize_features(ap.extract_mfcc(clean, sr), ex)
                if r and r.get("gate") == "high" and r["predictions"][0]["label"] in ("yes", "no"):
                    word = r["predictions"][0]["label"]
    except Exception:
        word = None
    finally:
        tmp.unlink(missing_ok=True)
    return {"answer": word or "unknown", "heard": res.get("text", "")}


@app.post("/api/recognize/confirm")
def confirm(history_id: int = Form(...), confirmed: bool = Form(...), corrected_label: str = Form("")):
    """Yes -> learn the predicted sentence. A correction -> learn the corrected sentence."""
    rec = db.get_recognition(history_id)
    if not rec:
        raise HTTPException(404, "Unknown recognition")
    prof = _profile(rec["profile_id"])
    language = prof["language"]
    corrected = corrected_label.strip() or None
    if corrected and corrected not in intent.PHRASE_IDS:
        raise HTTPException(400, "Unknown sentence")
    label = corrected if corrected else (rec["predicted_label"] if confirmed else None)
    if label == "unknown":
        label = None
    db.update_recognition_feedback(history_id, bool(confirmed and not corrected), corrected)
    pending = next(iter(PENDING.glob(f"pending_{history_id}.*")), None)
    learned = False
    if label and pending and pending.exists():
        dest = RECORDINGS / str(prof["id"]) / f"{label}_{history_id}{pending.suffix}"
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(pending), dest)
        db.save_recording(prof["id"], label, str(dest), 0)
        learned = True
    elif pending:
        pending.unlink(missing_ok=True)
    if not label:
        return {"ok": True, "learned": False, "sentence": None}
    return {"ok": True, "learned": learned, "sentence": intent.describe(label, language, prof["name"]),
            "examples": db.count_recordings_per_phrase(prof["id"]),
            "stats": db.get_recognition_stats(prof["id"])}


# ---------- teach more / free speak ----------
@app.post("/api/teach")
def teach(profile_id: int = Form(...), phrase_label: str = Form(...), audio: UploadFile = File(...)):
    prof = _profile(profile_id)
    if phrase_label not in intent.PHRASE_IDS:
        raise HTTPException(400, "Unknown sentence")
    n = db.count_recordings_per_phrase(profile_id).get(phrase_label, 0)
    dest = RECORDINGS / str(profile_id) / f"{phrase_label}_taught{n + 1}_{int(time.time())}{_ext(audio)}"
    _save_upload(audio, dest)
    db.save_recording(profile_id, phrase_label, str(dest), 0)
    return {"ok": True, "examples": db.count_recordings_per_phrase(profile_id)}


@app.get("/api/teach/progress")
def teach_progress(profile_id: int):
    _profile(profile_id)
    return {"examples": db.count_recordings_per_phrase(profile_id)}


@app.post("/api/free-speak")
def free_speak(profile_id: int = Form(...), audio: UploadFile = File(...)):
    """Any sentence: Whisper transcript (best effort, editable) plus the nearest known sentence."""
    language = _profile(profile_id)["language"]
    tmp = PENDING / f"free_{int(time.time() * 1000)}{_ext(audio)}"
    _save_upload(audio, tmp)
    try:
        res = baseline.transcribe(tmp, language)
    finally:
        tmp.unlink(missing_ok=True)
    if not res.get("available"):
        return {"available": False, "text": "",
                "message": "The Whisper model is not loaded yet (it needs internet once). Type your sentence instead."}
    out = {"available": True, "text": res.get("text", "")}
    if out["text"]:
        near = intent.closest_sentence(out["text"], language)
        if near["similarity"] >= 0.6:
            out["nearest"] = intent.describe(near["label"], language)
    return out


# ---------- evaluation (real numbers only) ----------
def _run_eval_job(quick: bool):
    from . import run_eval

    def cb(stage, frac):
        EVAL_STATE.update(stage=stage, progress=round(frac, 3))
    try:
        run_eval.run(data_dir=DATA, quick=quick, progress=cb, recogniser=recogniser, baseline=baseline)
        EVAL_STATE.update(status="done", stage="finished", progress=1.0, error="")
    except Exception as e:
        log.exception("Evaluation failed")
        EVAL_STATE.update(status="error", error=str(e)[:300])


@app.post("/api/eval/run")
def eval_run(quick: bool = True):
    if EVAL_STATE["status"] == "running":
        return {"started": False, **EVAL_STATE}
    EVAL_STATE.update(status="running", stage="starting", progress=0.0, error="")
    threading.Thread(target=_run_eval_job, args=(quick,), daemon=True).start()
    return {"started": True, **EVAL_STATE}


@app.get("/api/eval/status")
def eval_status():
    return EVAL_STATE


@app.get("/api/eval/results")
def eval_results():
    import json
    if not EVAL_FILE.exists():
        return JSONResponse({"available": False, "status": EVAL_STATE})
    data = json.loads(EVAL_FILE.read_text(encoding="utf-8"))
    data["available"] = True
    data["status"] = EVAL_STATE
    return data


@app.get("/eval")
def eval_redirect():
    from fastapi.responses import RedirectResponse
    return RedirectResponse("/#evaluation")


FRONTEND = ROOT / "frontend"
if FRONTEND.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND), html=True), name="frontend")
