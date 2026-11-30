import numpy as np

from backend import intent
from backend.recogniser import PersonalRecogniser, dtw_distance


def test_dtw_identical_is_zero_and_symmetric():
    a = np.random.default_rng(0).random((40, 26))
    b = np.random.default_rng(1).random((55, 26))
    assert dtw_distance(a, a) < 1e-9
    assert abs(dtw_distance(a, b) - dtw_distance(b, a)) < 1e-6
    assert dtw_distance(a, b) > 0


def test_dtw_prefers_time_stretched_copy():
    rng = np.random.default_rng(2)
    a = rng.random((40, 26))
    stretched = np.repeat(a, 2, axis=0)
    other = rng.random((60, 26))
    assert dtw_distance(a, stretched) < dtw_distance(a, other)


def test_recogniser_picks_the_matching_label_with_calibrated_confidence():
    rng = np.random.default_rng(3)
    protos = {l: rng.standard_normal((26, 60)) for l in ("a", "b", "c")}
    ex = [{"phrase_label": l, "features": p + 0.1 * rng.standard_normal(p.shape), "weight": 1.0}
          for l, p in protos.items() for _ in range(3)]
    res = PersonalRecogniser().recognize_features(protos["b"] + 0.1 * rng.standard_normal((26, 60)), ex)
    assert res["top_prediction"] == "b" and res["gate"] in ("high", "medium")
    assert abs(sum(p["confidence"] for p in PersonalRecogniser().score_labels(protos["a"], ex)) - 1) < 1e-6


def test_no_examples_is_handled():
    assert PersonalRecogniser().recognize_features(np.zeros((26, 10)), [])["predictions"] == []


def test_gates():
    g = PersonalRecogniser.gate_for
    assert g(0.9) == "high" and g(0.6) == "medium" and g(0.2) == "low"


def test_intent_data_complete():
    for lang in intent.LANGUAGES:
        assert all(intent.sentence_text(p, lang) for p in intent.PHRASE_IDS)
    assert all(p in intent.MEANING for p in intent.PHRASE_IDS)


def test_similarity_keeps_tamil_marks():
    t = intent.sentence_text("i_need_water", "tamil")
    assert intent.similarity(t, t) == 1.0
    assert intent.closest_sentence("i need water", "english")["label"] == "i_need_water"
    assert intent.closest_sentence("", "english")["label"] is None


def test_single_known_sentence_is_never_overconfident():
    rng = np.random.default_rng(4)
    p = rng.standard_normal((26, 60))
    ex = [{"phrase_label": "only", "features": p, "weight": 1.0}]
    res = PersonalRecogniser().recognize_features(rng.standard_normal((26, 60)), ex)
    assert res["gate"] == "medium" and res["top_confidence"] < 0.75


def test_spoken_yes_no_in_three_languages():
    assert intent.yes_no("Yes.") == "yes" and intent.yes_no("yeah that's right") == "yes"
    assert intent.yes_no("No, no") == "no" and intent.yes_no("nahi") == "no"
    assert intent.yes_no("ஆம்") == "yes" and intent.yes_no("இல்லை") == "no"
    assert intent.yes_no("हाँ") == "yes" and intent.yes_no("नहीं") == "no"
    assert intent.yes_no("") is None and intent.yes_no("water please") is None


def test_call_message_uses_the_persons_name():
    d = intent.describe("call_arun", "english", "Ravi (demo)")
    assert "Ravi" in d["call_text"] and d["call_english"]
    assert intent.describe("i_need_water", "english")["call_text"] is None
