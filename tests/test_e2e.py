"""End-to-end API test on SIMULATED voices (needs ffmpeg + espeak-ng, no internet)."""
import io
import random

import pytest
from fastapi.testclient import TestClient

from backend import intent
from backend.main import app

LANG = "english"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def demo(client):
    r = client.post("/api/profiles/demo", data={"language": LANG})
    assert r.status_code == 200, r.text
    return r.json()


def test_health(client):
    assert client.get("/api/health").json()["status"] == "ok"


def test_demo_profile_has_examples_and_contacts(demo):
    assert demo["simulated"] is True
    assert len(demo["contacts"]) >= 4
    assert all(demo["examples"].get(s) == 3 for s in intent.PHRASE_IDS)


def test_recognises_held_out_simulated_voices(client, demo):
    pid = demo["profile"]["id"]
    correct = 0
    for sid in intent.PHRASE_IDS:
        clip = client.get("/api/demo-clip", params={"language": LANG, "phrase": sid})
        assert clip.status_code == 200 and clip.headers["x-phrase-id"] == sid
        r = client.post("/api/recognize", data={"profile_id": pid},
                        files={"audio": ("c.wav", io.BytesIO(clip.content), "audio/wav")}).json()
        assert r["status"] == "ok"
        if r["predictions"][0]["label"] == sid:
            correct += 1
    assert correct >= 13, f"only {correct}/16 correct"


def test_learning_loop_adds_example(client, demo):
    pid = demo["profile"]["id"]
    prog = lambda: sum(client.get("/api/teach/progress", params={"profile_id": pid}).json()["examples"].values())
    clip = client.get("/api/demo-clip", params={"language": LANG, "phrase": "i_need_water"}).content
    r = client.post("/api/recognize", data={"profile_id": pid},
                    files={"audio": ("c.wav", io.BytesIO(clip), "audio/wav")}).json()
    before = prog()
    c = client.post("/api/recognize/confirm", data={"history_id": r["history_id"], "confirmed": "true"}).json()
    assert c["learned"] and c["sentence"]["label"] == r["predictions"][0]["label"]
    assert prog() == before + 1


def test_correction_learns_corrected_label(client, demo):
    pid = demo["profile"]["id"]
    clip = client.get("/api/demo-clip", params={"language": LANG, "phrase": "thank_you"}).content
    r = client.post("/api/recognize", data={"profile_id": pid},
                    files={"audio": ("c.wav", io.BytesIO(clip), "audio/wav")}).json()
    n0 = client.get("/api/teach/progress", params={"profile_id": pid}).json()["examples"]["please_repeat"]
    c = client.post("/api/recognize/confirm", data={"history_id": r["history_id"], "confirmed": "false",
                                                    "corrected_label": "please_repeat"}).json()
    assert c["sentence"]["label"] == "please_repeat"
    n1 = client.get("/api/teach/progress", params={"profile_id": pid}).json()["examples"]["please_repeat"]
    assert n1 == n0 + 1


def test_rejection_learns_nothing(client, demo):
    pid = demo["profile"]["id"]
    clip = client.get("/api/demo-clip", params={"language": LANG}).content
    r = client.post("/api/recognize", data={"profile_id": pid},
                    files={"audio": ("c.wav", io.BytesIO(clip), "audio/wav")}).json()
    total0 = sum(client.get("/api/teach/progress", params={"profile_id": pid}).json()["examples"].values())
    c = client.post("/api/recognize/confirm", data={"history_id": r["history_id"], "confirmed": "false"}).json()
    assert c["learned"] is False
    total1 = sum(client.get("/api/teach/progress", params={"profile_id": pid}).json()["examples"].values())
    assert total1 == total0


def test_silence_is_not_guessed(client, demo):
    import numpy as np, soundfile as sf
    buf = io.BytesIO()
    sf.write(buf, np.zeros(16000 * 2, dtype="float32"), 16000, format="WAV")
    r = client.post("/api/recognize", data={"profile_id": demo["profile"]["id"]},
                    files={"audio": ("s.wav", io.BytesIO(buf.getvalue()), "audio/wav")}).json()
    assert r["status"] == "no_speech"


def test_empty_upload_is_rejected_politely(client, demo):
    r = client.post("/api/recognize", data={"profile_id": demo["profile"]["id"]},
                    files={"audio": ("e.webm", io.BytesIO(b"abc"), "audio/webm")})
    assert r.status_code == 400


def test_blank_profile_asks_to_be_taught_then_learns(client):
    p = client.post("/api/profiles/new", data={"name": "Test voice", "language": LANG}).json()["profile"]
    clip = client.get("/api/demo-clip", params={"language": LANG, "phrase": "i_need_food"}).content
    r = client.post("/api/recognize", data={"profile_id": p["id"]},
                    files={"audio": ("c.wav", io.BytesIO(clip), "audio/wav")}).json()
    assert r["status"] in ("not_understood", "free")
    c = client.post("/api/recognize/confirm", data={"history_id": r["history_id"], "confirmed": "false",
                                                    "corrected_label": "i_need_food"}).json()
    assert c["learned"] and c["examples"]["i_need_food"] == 1
    r2 = client.post("/api/recognize", data={"profile_id": p["id"]},
                     files={"audio": ("c.wav", io.BytesIO(clip), "audio/wav")}).json()
    assert r2["predictions"][0]["label"] == "i_need_food"


def test_languages_and_eval_endpoints(client):
    assert len(client.get("/api/phrases", params={"language": "tamil"}).json()["phrases"]) == 16
    assert client.get("/api/phrases", params={"language": "klingon"}).status_code == 400
    assert "available" in client.get("/api/eval/results").json()
