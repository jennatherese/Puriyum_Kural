"""
Meaning of the known sentences, what is said on a call, and how the contact replies.
Everything here is deterministic and offline. Three languages: English, Tamil, Hindi.
"""
import difflib
import json
import unicodedata
from pathlib import Path
from typing import Dict, List, Optional

PHRASES_PATH = Path(__file__).parent / "phrases.json"
_DATA = json.loads(PHRASES_PATH.read_text(encoding="utf-8"))

PHRASE_IDS: List[str] = _DATA["phrases"]
TRANSLATIONS: Dict[str, Dict[str, str]] = _DATA["translations"]
LANGUAGES = ["english", "tamil", "hindi"]

MEANING = {
    "i_need_water": "You need water.", "i_need_medicine": "You need your medicine.",
    "i_need_food": "You want food.", "i_need_toilet": "You need to use the toilet.",
    "i_am_in_pain": "You are in pain.", "yes": "You mean yes.", "no": "You mean no.",
    "thank_you": "You are saying thank you.", "please_repeat": "You are asking them to repeat.",
    "help_emergency": "You need urgent help.",
    "call_meena": "You want to call Meena.", "call_priya": "You want to call Priya.",
    "call_arun": "You want to call Arun.", "call_doctor": "You want to call the doctor.",
    "call_medical_shop": "You want to call the medical shop.", "end_call": "You want to end the call.",
}

# Saying one of these places a call to this contact (contact_type in the contacts table).
CONTACT_FOR = {"call_meena": "meena", "call_priya": "priya", "call_arun": "arun",
               "call_doctor": "doctor", "call_medical_shop": "shop", "help_emergency": "arun"}
URGENT = {"help_emergency", "i_am_in_pain"}
ALWAYS_CONFIRM = {"help_emergency"}   # emergencies are always double-checked

# First thing the contact hears when the call connects (the person's name is filled in).
INTRO = {"english": "Hello, this is {name}, speaking through my voice assistant.",
         "tamil": "வணக்கம், நான் {name}. என் குரல் உதவியாளர் மூலம் பேசுகிறேன்.",
         "hindi": "नमस्ते, मैं {name} हूँ। मैं अपने वॉइस असिस्टेंट से बोल रहा हूँ।"}
EMERGENCY = {"english": "This is {name}. Emergency. I need help right now.",
             "tamil": "இது {name}. அவசரம். எனக்கு உடனே உதவி வேண்டும்.",
             "hindi": "मैं {name} हूँ। आपातकाल है। मुझे अभी मदद चाहिए।"}

# How the contact answers on the call (scripted for the demo call).
REPLY = {
    "i_need_water": {"english": "Okay, I am bringing water right now.", "tamil": "சரி, இப்போதே தண்ணீர் கொண்டு வருகிறேன்.", "hindi": "ठीक है, अभी पानी आ रहा है।"},
    "i_need_medicine": {"english": "Okay, I will bring your medicine.", "tamil": "சரி, உங்கள் மருந்தை கொண்டு வருகிறேன்.", "hindi": "ठीक है, आपकी दवा आ रही है।"},
    "i_need_food": {"english": "I will get your food ready.", "tamil": "உங்கள் உணவை தயார் செய்கிறேன்.", "hindi": "आपका खाना तैयार हो रहा है।"},
    "i_need_toilet": {"english": "I am coming to help you.", "tamil": "உங்களுக்கு உதவ வருகிறேன்.", "hindi": "मदद के लिए आ रहे हैं।"},
    "i_am_in_pain": {"english": "I am calling the doctor. Please stay calm.", "tamil": "டாக்டரை அழைக்கிறேன். பயப்பட வேண்டாம்.", "hindi": "डॉक्टर को बुला रहे हैं। घबराइए मत।"},
    "yes": {"english": "Okay, good.", "tamil": "சரி, நல்லது.", "hindi": "ठीक है, अच्छा।"},
    "no": {"english": "Okay, no problem.", "tamil": "சரி, பரவாயில்லை.", "hindi": "ठीक है, कोई बात नहीं।"},
    "thank_you": {"english": "You are welcome. Take care.", "tamil": "பரவாயில்லை. பத்திரமாக இருங்கள்.", "hindi": "कोई बात नहीं। अपना ध्यान रखिए।"},
    "please_repeat": {"english": "Sure, I will say it again.", "tamil": "சரி, மீண்டும் சொல்கிறேன்.", "hindi": "ठीक है, दोबारा बताते हैं।"},
    "help_emergency": {"english": "I am coming right now! Stay where you are.", "tamil": "இப்போதே வருகிறேன்! அங்கேயே இருங்கள்.", "hindi": "अभी आ रहे हैं! वहीं रहिए।"},
}

YES_WORDS = {"yes", "yeah", "yep", "yup", "ok", "okay", "correct", "right", "sure", "haan", "han", "ha", "haa", "ji",
             "sahi", "theek", "thik", "aam", "aama", "amam", "sari", "ஆம்", "ஆமா", "ஆமாம்", "சரி", "हाँ", "हां", "हा", "जी", "ठीक", "सही"}
NO_WORDS = {"no", "nope", "nah", "nahi", "nahin", "na", "illa", "illai", "venda", "vendam", "வேண்டாம்", "இல்லை", "இல்ல", "வேணாம்",
            "नहीं", "नही", "ना", "गलत"}


def first_name(profile_name: str) -> str:
    return (profile_name or "").split("(")[0].strip().split(" ")[0] or "your family member"


def sentence_text(label: str, language: str) -> str:
    return TRANSLATIONS.get(language, TRANSLATIONS["english"]).get(label, label)


def describe(label: str, language: str, name: str = "") -> Dict:
    nm = first_name(name)
    intro = (EMERGENCY if label == "help_emergency" else INTRO) if label in CONTACT_FOR else None
    rep = REPLY.get(label)
    return {
        "label": label,
        "text": sentence_text(label, language),
        "english": TRANSLATIONS["english"].get(label, label),
        "meaning": MEANING.get(label, ""),
        "contact_type": CONTACT_FOR.get(label),
        "urgent": label in URGENT,
        "always_confirm": label in ALWAYS_CONFIRM,
        "call_text": intro[language].format(name=nm) if intro else None,
        "call_english": intro["english"].format(name=nm) if intro else None,
        "reply": rep[language] if rep else None,
        "reply_english": rep["english"] if rep else None,
    }


def phrase_list(language: str) -> List[Dict]:
    return [describe(p, language) for p in PHRASE_IDS]


def normalise(text: str) -> str:
    """Lower-case, drop punctuation/symbols but keep letters and combining marks."""
    out = []
    for ch in (text or "").lower():
        if unicodedata.category(ch)[0] in ("P", "S"):
            continue
        out.append(ch)
    return " ".join("".join(out).split())


def similarity(a: str, b: str) -> float:
    a, b = normalise(a), normalise(b)
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def closest_sentence(text: str, language: str) -> Dict:
    best, best_s = None, 0.0
    for pid in PHRASE_IDS:
        s = similarity(text, sentence_text(pid, language))
        if s > best_s:
            best, best_s = pid, s
    return {"label": best, "similarity": best_s}


def yes_no(text: str):
    """'yes' / 'no' / None from a spoken answer (any of the three languages)."""
    toks = normalise(text).split()
    y = any(t in YES_WORDS or any(similarity(t, w) >= 0.85 for w in YES_WORDS if len(w) > 3) for t in toks)
    n = any(t in NO_WORDS or any(similarity(t, w) >= 0.85 for w in NO_WORDS if len(w) > 3) for t in toks)
    if y and not n:
        return "yes"
    if n and not y:
        return "no"
    return None
