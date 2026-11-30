# Puriyum Kural (புரியும் குரல்)

A voice phone for people whose speech is unclear (after a stroke, Parkinson's, cerebral palsy).
The person says "Call Meena" in their own way. A **personal model built from their own voice** understands it,
the phone **places the call** and the conversation continues by voice. Clear voice: it acts at once.
Unclear voice or an emergency: it asks first, by voice. English, Tamil and Hindi (the whole app and the spoken conversation switch).

Prototype for *India Runs on Voice*.

## Run (no keys, no accounts)

```
docker compose up --build
```

Open <http://localhost:8000> in Chrome or Edge. The first build takes a few minutes (it downloads the Whisper tiny model and generates the demo voices).

## Environment variables / API keys

None needed. No keys, no accounts. Everything runs offline in the container (open-source Whisper tiny is optional and downloaded at build time).

## Try it

1. Open **Phone**, tap the start button **once** (the browser needs this for microphone permission). After that it is voice only.
2. Say "Call Meena" (or Priya, Arun, the doctor, the medical shop). A clear voice is acted on immediately, the call rings and connects.
3. On the call, say "I need water", "I am in pain", "Thank you"... it says it aloud clearly and the contact answers. Say "End the call" to hang up.
4. Say "Help, emergency": emergencies are always confirmed first (say yes / no).
5. Unclear voice: it asks "Did you mean ...?" and you answer yes / no by voice. Every confirmed sentence is learned.
6. Switch language (top right): the screens, the questions and the spoken conversation all change.
7. No person handy? Open `http://localhost:8000/?dev=1`: a panel plays sample voices. Or play the clips from `sample_voices` near the mic.
8. **Teach more** (optional), **Free speech** (any sentence, said aloud), **Evaluation** (personal model vs Whisper on held-out clips).

## How it works

Audio (browser mic) → ffmpeg 16 kHz mono → noise reduction → MFCC (+deltas) → DTW against the person's learned examples,
calibrated confidence → confirm → clear synthesised message. Backend: FastAPI + SQLite. Frontend: plain JS + three.js (no build step).

## Honest limits

- Demo voices are **simulated** (espeak-ng + distortion). Not patient data, not clinically validated.
- The call is a **demo call** to scripted contacts. Real calling (Exotel/Twilio) is the next step.
- Spoken Tamil/Hindi needs a Tamil/Hindi voice on the device (Chrome on Android/Windows usually has one). Otherwise spoken output falls back to English while the screen stays in the chosen language.
- The personal model recognises a **closed set of 16 sentences**; Whisper is open-vocabulary. The Evaluation page also shows Whisper + nearest known sentence, the fairer comparison.
- Not a medical device.

## Tests

```
docker compose run --rm app pytest -q
```
