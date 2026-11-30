import { initScene } from "/js/scene.js";

/* ---------- helpers ---------- */
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const rand = (a, b) => a + Math.random() * (b - a);
const store = {
  get(k, d) { try { const v = JSON.parse(localStorage.getItem(k)); return v ?? d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* storage blocked */ } },
};
const ICONS = {
  mic: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="3" width="6" height="12" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3M8 21h8"/></svg>',
  stop: '<svg viewBox="0 0 24 24" fill="currentColor"><rect x="7" y="7" width="10" height="10" rx="2"/></svg>',
  brain: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><path d="M3 12h2M7 7v10M11 4v16M15 8v8M19 10v4M21 12h0"/></svg>',
  check: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="m8 12.5 2.8 2.8L16 9.5"/></svg>',
  phone: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 6a2 2 0 0 1 2-2z"/></svg>',
};
const LANG_NAME = { english: "English", tamil: "தமிழ்", hindi: "हिन्दी" };
const SPEECH_CODE = { english: "en", tamil: "ta", hindi: "hi" };
const REPLIES = {
  english: ["OK, I am coming", "Not available right now"],
  tamil: ["சரி, நான் வருகிறேன்", "இப்போது இயலாது"],
  hindi: ["ठीक है, मैं आ रहा हूँ", "अभी उपलब्ध नहीं हूँ"],
};
const MAX_SECONDS = 8;

const S = {
  lang: store.get("pk_lang", "english"), mode: "demo", profile: null, contacts: [], contact: null,
  phrases: [], scene: null, last: null, pick: null, truth: null, step: "contact", ready: false, call: 0,
};

/* ---------- ui bits ---------- */
let toastTimer;
function toast(msg, err = false, ms = 4500) {
  const t = $("#toast"); t.textContent = msg; t.className = "toast" + (err ? " err" : ""); t.hidden = false;
  clearTimeout(toastTimer); toastTimer = setTimeout(() => (t.hidden = true), ms);
}
function busy(msg) { if (msg) { $("#busyMsg").textContent = msg; $("#busy").hidden = false; } else $("#busy").hidden = true; }
async function api(path, { method = "GET", form } = {}) {
  let r;
  try { r = await fetch(path, { method, body: form }); } catch { throw new Error("Cannot reach the server. Is it running?"); }
  if (!r.ok) {
    let m = ""; try { const j = await r.json(); m = j.detail || j.message || ""; } catch { /* not json */ }
    throw new Error(typeof m === "string" && m ? m : `Server error (${r.status})`);
  }
  return r;
}
const getJSON = async (p, o) => (await api(p, o)).json();
function fd(obj) { const f = new FormData(); Object.entries(obj).forEach(([k, v]) => f.append(k, v)); return f; }
const sentence = (label) => S.phrases.find((p) => p.label === label) || { label, text: label, english: label, meaning: "" };
const initial = (name) => (name || "?").trim()[0].toUpperCase();

/* ---------- split letters ---------- */
const seg = window.Intl && Intl.Segmenter ? new Intl.Segmenter(undefined, { granularity: "grapheme" }) : null;
const graphemes = (w) => (seg ? [...seg.segment(w)].map((s) => s.segment) : Array.from(w));
function splitText(node) {
  const text = node.dataset.text, fx = node.dataset.fx; let i = 0;
  node.textContent = ""; node.setAttribute("aria-label", text);
  text.split(" ").forEach((w, wi, arr) => {
    const ws = document.createElement("span"); ws.className = "word"; ws.setAttribute("aria-hidden", "true");
    for (const g of graphemes(w)) {
      const c = document.createElement("span"); c.className = "ch"; c.textContent = g; c.style.setProperty("--i", i++);
      if (fx === "scatter") {
        c.style.setProperty("--x", rand(-320, 320) + "px"); c.style.setProperty("--y", rand(-260, 260) + "px");
        c.style.setProperty("--r", rand(-140, 140) + "deg"); c.style.setProperty("--s", rand(0.2, 2.4)); c.style.setProperty("--b", "6px");
      }
      ws.appendChild(c);
    }
    node.appendChild(ws);
    if (wi < arr.length - 1) { const sp = document.createElement("span"); sp.className = "sp"; sp.setAttribute("aria-hidden", "true"); node.appendChild(sp); }
  });
}
const io = new IntersectionObserver((entries) => {
  entries.forEach((e) => { if (e.isIntersecting && S.ready) e.target.classList.add("in"); });
}, { threshold: 0.35 });
function watchSplits(root = document) { $$(".split", root).forEach((n) => { if (!n.closest("#splash")) { io.unobserve(n); io.observe(n); } }); }
function replay(root) { $$(".split", root).forEach((n) => n.classList.remove("in")); watchSplits(root); }

function buildWaves() {
  const mk = (fill, amp, ph) => {
    let d = `M0,${60 + ph}`;
    for (let k = 0; k < 4; k++) { const x = k * 720; d += ` C${x + 180},${60 + ph - amp} ${x + 540},${60 + ph + amp} ${x + 720},${60 + ph}`; }
    return `<svg viewBox="0 0 2880 120" preserveAspectRatio="none"><path d="${d} L2880,120 L0,120 Z" fill="${fill}"/></svg>`;
  };
  $("#waves").innerHTML = mk("#3B1485", 40, -6) + mk("#8B3DFF", 34, 8) + mk("#F7F1FF", 30, 22);
}

/* ---------- speech out ---------- */
function voicesReady() {
  return new Promise((res) => {
    if (!("speechSynthesis" in window)) return res([]);
    const v = speechSynthesis.getVoices(); if (v.length) return res(v);
    const done = () => res(speechSynthesis.getVoices());
    speechSynthesis.addEventListener("voiceschanged", done, { once: true }); setTimeout(done, 1200);
  });
}
async function speak(text, english, lang) {
  if (!("speechSynthesis" in window)) { toast("This browser cannot speak aloud. The message is shown in large text.", true); return false; }
  const voices = await voicesReady(); const code = SPEECH_CODE[lang] || "en";
  let voice = voices.find((v) => v.lang.toLowerCase().replace("_", "-").startsWith(code + "-in")) || voices.find((v) => v.lang.toLowerCase().startsWith(code));
  let say = text, use = lang;
  if (!voice && lang !== "english") {
    toast(`This device has no ${LANG_NAME[lang]} voice, so it speaks the English meaning.`);
    voice = voices.find((v) => v.lang.toLowerCase().startsWith("en-in")) || voices.find((v) => v.lang.toLowerCase().startsWith("en"));
    say = english; use = "english";
  }
  return new Promise((res) => {
    speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(say); if (voice) u.voice = voice;
    u.lang = voice ? voice.lang : (use === "english" ? "en-IN" : code); u.rate = 0.88; u.pitch = 1;
    u.onend = () => res(true); u.onerror = () => res(false); setTimeout(() => res(true), 14000);
    speechSynthesis.speak(u);
  });
}

/* ---------- microphone ---------- */
function pickMime() { return ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus", "audio/mp4"].find((m) => window.MediaRecorder && MediaRecorder.isTypeSupported(m)) || ""; }
async function startRecorder(onLevel) {
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || !window.MediaRecorder)
    throw new Error("The microphone is not available here. Open the app at http://localhost:8000 in Chrome or Edge, or use the sample voice button.");
  let stream;
  try { stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } }); }
  catch { throw new Error("Microphone blocked. Click the lock icon in the address bar, allow the microphone, then try again. Or use the sample voice button."); }
  const mime = pickMime(), chunks = [];
  const mr = new MediaRecorder(stream, mime ? { mimeType: mime } : {});
  mr.ondataavailable = (e) => e.data.size && chunks.push(e.data);
  const ac = new (window.AudioContext || window.webkitAudioContext)(), an = ac.createAnalyser(); an.fftSize = 512;
  ac.createMediaStreamSource(stream).connect(an); const buf = new Uint8Array(an.fftSize); let raf = 0;
  const loop = () => { an.getByteTimeDomainData(buf); let s = 0; for (const b of buf) { const x = (b - 128) / 128; s += x * x; } onLevel(Math.min(1, Math.sqrt(s / buf.length) * 5)); raf = requestAnimationFrame(loop); };
  loop(); mr.start(200); const t0 = performance.now();
  return {
    stop: () => new Promise((res) => {
      mr.onstop = () => { cancelAnimationFrame(raf); stream.getTracks().forEach((t) => t.stop()); ac.close().catch(() => {}); onLevel(0);
        res({ blob: new Blob(chunks, { type: mr.mimeType || mime || "audio/webm" }), seconds: (performance.now() - t0) / 1000 }); };
      if (mr.state !== "inactive") mr.stop(); else mr.onstop();
    }),
  };
}
const extFor = (blob) => (blob.type.includes("ogg") ? "ogg" : blob.type.includes("mp4") ? "mp4" : blob.type.includes("wav") ? "wav" : "webm");

/** Wire a mic button: tap to start, tap again (or 8 s) to stop, then onBlob(blob). */
function bindMic(btn, hint, onBlob) {
  let rec = null, timer = null, left = MAX_SECONDS;
  const idleHint = hint ? hint.textContent : "";
  async function finish() {
    clearInterval(timer); if (!rec) return; const r = rec; rec = null;
    btn.classList.remove("rec"); btn.innerHTML = ICONS.mic; S.scene?.setMode("idle");
    const { blob, seconds } = await r.stop();
    if (seconds < 0.5) { toast("That was very short. Tap, speak, then tap again."); if (hint) hint.textContent = idleHint; return; }
    onBlob(blob);
  }
  btn.innerHTML = ICONS.mic;
  btn.onclick = async () => {
    if (rec) return finish();
    try { rec = await startRecorder((l) => S.scene?.setLevel(l)); } catch (e) { toast(e.message, true, 8000); return; }
    btn.classList.add("rec"); btn.innerHTML = ICONS.stop; S.scene?.setMode("listening"); left = MAX_SECONDS;
    if (hint) hint.textContent = `Listening… tap to stop (${left}s)`;
    timer = setInterval(() => { left--; if (hint) hint.textContent = `Listening… tap to stop (${left}s)`; if (left <= 0) finish(); }, 1000);
  };
}

/* ---------- profile / data ---------- */
async function loadPhrases() { S.phrases = (await getJSON("/api/phrases?language=" + S.lang + "&name=" + encodeURIComponent(S.profile?.name || ""))).phrases; }
async function loadProfile() {
  if (S.profile && S.profile.language === S.lang && S.profile.mode === S.mode) return;
  busy(S.mode === "demo" ? "Preparing the demo profile…" : "Opening your profile…");
  try {
    let r;
    if (S.mode === "demo") r = await getJSON("/api/profiles/demo", { method: "POST", form: fd({ language: S.lang }) });
    else {
      const key = "pk_mine_" + S.lang, id = store.get(key, 0);
      const list = id ? (await getJSON("/api/profiles")).profiles : [];
      if (id && list.some((p) => p.id === id)) {
        r = { profile: list.find((p) => p.id === id), contacts: (await getJSON("/api/contacts?profile_id=" + id)).contacts };
      } else {
        r = await getJSON("/api/profiles/new", { method: "POST", form: fd({ name: "My voice", language: S.lang }) });
        store.set(key, r.profile.id);
      }
    }
    S.profile = { ...r.profile, mode: S.mode }; S.contacts = r.contacts; S.contact = null;
  } finally { busy(); }
}

function attachOrb(mode = "idle") { S.scene?.setAnchor($(".orb-anchor")); S.scene?.setMode(mode); if (S.scene) document.body.classList.add("has-webgl"); }
function noOrb() { S.scene?.setAnchor(null); S.scene?.setLevel(0); S.scene?.setMode("idle"); }

/* ---------- PHONE: speak a name, it calls, you talk (voice only) ---------- */
const DEV = new URLSearchParams(location.search).has("dev");
const NAMES = {
  meena: { english: "Meena", tamil: "மீனா", hindi: "मीना" },
  priya: { english: "Priya", tamil: "பிரியா", hindi: "प्रिया" },
  arun: { english: "Arun", tamil: "அருண்", hindi: "अरुण" },
  doctor: { english: "Dr. Anand", tamil: "டாக்டர் ஆனந்த்", hindi: "डॉ. आनंद" },
  shop: { english: "City Medical Shop", tamil: "சிட்டி மெடிக்கல் ஷாப்", hindi: "सिटी मेडिकल शॉप" },
};
const cname = (c) => (NAMES[c.contact_type] || {})[S.lang] || c.name;
const UI = {
  english: { start: "Tap once to begin", startNote: "After this, just speak. No more tapping.", listening: "Listening", say: "Say", thinking: "Understanding…",
    did: "Did you mean", yn: "Say yes or no.", calling: "Calling", connected: "Connected", ended: "Call ended", again: "Sorry, I did not catch that. Please say it again.",
    emerg: "Emergency. Shall I call for help? Say yes or no.", sure: "I think you said", cancelled: "Okay, cancelled.", aloud: "Said aloud", ready: "Ready. Say whom to call.",
    heard: "Heard", meaning: "Meaning", conf: "Confidence", how: "How it was decided", auto: "Clear voice: done without asking", ask: "Unclear voice: asked first", emergencyAsk: "Emergency: always asked first",
    inCall: "On a call. Speak, or say “end the call”.", freeOk: "Okay, I will say it.", freeReply: "Okay, understood.", hello: "Hello, {n} here.", yes: "YES", no: "NO", live: "LIVE UNDERSTANDING", mic: "Microphone is on", prompt: "Say, for example", end: "END", wait: "Waiting for your voice" },
  tamil: { start: "தொடங்க ஒரு முறை தொடுங்கள்", startNote: "இதற்குப் பிறகு பேசினால் போதும்.", listening: "கேட்கிறேன்", say: "சொல்லுங்கள்", thinking: "புரிந்துகொள்கிறேன்…",
    did: "நீங்கள் சொன்னது", yn: "ஆம் அல்லது இல்லை என்று சொல்லுங்கள்.", calling: "அழைக்கிறேன்", connected: "இணைந்தது", ended: "அழைப்பு முடிந்தது", again: "மன்னிக்கவும், புரியவில்லை. மீண்டும் சொல்லுங்கள்.",
    emerg: "அவசரம். உதவிக்கு அழைக்கட்டுமா? ஆம் அல்லது இல்லை என்று சொல்லுங்கள்.", sure: "நீங்கள் சொன்னது", cancelled: "சரி, ரத்து செய்யப்பட்டது.", aloud: "சத்தமாகச் சொன்னது", ready: "தயார். யாரை அழைக்க வேண்டும் என்று சொல்லுங்கள்.",
    heard: "கேட்டது", meaning: "பொருள்", conf: "நம்பிக்கை", how: "எப்படி முடிவானது", auto: "தெளிவான குரல்: கேட்காமல் செய்தது", ask: "தெளிவில்லை: முதலில் கேட்டது", emergencyAsk: "அவசரம்: எப்போதும் முதலில் கேட்கும்",
    inCall: "அழைப்பில் உள்ளீர்கள். பேசுங்கள், அல்லது “அழைப்பை முடி” என்று சொல்லுங்கள்.", freeOk: "சரி, சொல்கிறேன்.", freeReply: "சரி, புரிந்தது.", hello: "வணக்கம், {n} பேசுகிறேன்.", yes: "ஆம்", no: "இல்லை", live: "நேரடி புரிதல்", mic: "மைக் இயங்குகிறது", prompt: "உதாரணமாக", end: "முடி", wait: "உங்கள் குரலுக்காகக் காத்திருக்கிறேன்" },
  hindi: { start: "शुरू करने के लिए एक बार छुएँ", startNote: "इसके बाद सिर्फ़ बोलिए।", listening: "सुन रहा हूँ", say: "बोलिए", thinking: "समझ रहा हूँ…",
    did: "क्या आपने कहा", yn: "हाँ या नहीं कहिए।", calling: "फ़ोन लगा रहा हूँ", connected: "जुड़ गया", ended: "कॉल खत्म", again: "माफ़ कीजिए, समझ नहीं आया। कृपया फिर से बोलिए।",
    emerg: "आपातकाल। क्या मैं मदद के लिए फ़ोन करूँ? हाँ या नहीं कहिए।", sure: "आपने कहा", cancelled: "ठीक है, रद्द किया।", aloud: "ज़ोर से कहा", ready: "तैयार। बताइए किसे फ़ोन करना है।",
    heard: "सुना", meaning: "मतलब", conf: "भरोसा", how: "कैसे तय हुआ", auto: "साफ़ आवाज़: बिना पूछे किया", ask: "आवाज़ साफ़ नहीं: पहले पूछा", emergencyAsk: "आपातकाल: हमेशा पहले पूछता है",
    inCall: "कॉल पर हैं। बोलिए, या “फ़ोन काट दो” कहिए।", freeOk: "ठीक है, बोलता हूँ।", freeReply: "ठीक है, समझ गया।", hello: "नमस्ते, {n} बोल रहा हूँ।", yes: "हाँ", no: "नहीं", live: "लाइव समझ", mic: "माइक चालू है", prompt: "जैसे", end: "काटें", wait: "आपकी आवाज़ का इंतज़ार" },
};
const U = () => UI[S.lang];
const CONTACT_HELLO = { english: (n) => `Hello, ${n} here.`, tamil: (n) => `வணக்கம், ${n} பேசுகிறேன்.`, hindi: (n) => `नमस्ते, ${n} बोल रहा हूँ।` };

/* hands-free listener: records one utterance at a time, no buttons */
class HandsFree {
  constructor(onLevel) { this.onLevel = onLevel; this.waiter = null; this.paused = true; this.floor = 0.006; this.pre = []; this.cur = null; this.lastVoice = 0; this.startAt = 0; }
  async start() {
    if (!navigator.mediaDevices?.getUserMedia) throw new Error("The microphone is not available here. Open http://localhost:8000 in Chrome or Edge.");
    let stream;
    try { stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } }); }
    catch { throw new Error("Microphone blocked. Click the lock icon in the address bar, allow the microphone, then reload."); }
    this.stream = stream; const AC = window.AudioContext || window.webkitAudioContext; this.ctx = new AC(); this.sr = this.ctx.sampleRate;
    const src = this.ctx.createMediaStreamSource(stream), proc = this.ctx.createScriptProcessor(4096, 1, 1), mute = this.ctx.createGain(); mute.gain.value = 0;
    proc.onaudioprocess = (e) => this.feed(new Float32Array(e.inputBuffer.getChannelData(0)));
    src.connect(proc); proc.connect(mute); mute.connect(this.ctx.destination);
    await this.ctx.resume(); this.paused = false;
  }
  feed(buf) {
    let s = 0; for (let i = 0; i < buf.length; i++) s += buf[i] * buf[i]; const rms = Math.sqrt(s / buf.length), now = performance.now();
    if (this.paused) { this.onLevel(0); this.pre = []; this.cur = null; return; }
    this.onLevel(Math.min(1, rms * 6));
    const thr = Math.max(0.015, this.floor * 2.8);
    if (!this.cur) {
      if (rms < thr) this.floor = Math.min(0.05, this.floor * 0.95 + rms * 0.05);
      this.pre.push(buf); if (this.pre.length > 3) this.pre.shift();
      if (rms >= thr) { this.cur = [...this.pre, buf]; this.pre = []; this.lastVoice = now; this.startAt = now; this.voiced = 1; }
      return;
    }
    this.cur.push(buf); if (rms >= thr) { this.lastVoice = now; this.voiced++; }
    if (now - this.lastVoice > 1100 || now - this.startAt > 8000) this.finish(now);
  }
  finish(now) {
    const chunks = this.cur, voiced = this.voiced; this.cur = null;
    if (!(now - this.startAt - 1100 > 400 || voiced * 4096 / this.sr > 0.35)) return;   // too short: noise or click
    this.deliver(wavBlob(chunks, this.sr));
  }
  deliver(blob) { const w = this.waiter; if (w) { this.waiter = null; clearTimeout(w.t); w.res(blob); } }
  inject(blob) { this.deliver(blob); }
  pause() { this.paused = true; } resume() { this.pre = []; this.cur = null; this.paused = false; }
  waitUtterance(ms = 0) {
    return new Promise((res) => { this.waiter = { res, t: ms ? setTimeout(() => { this.waiter = null; res(null); }, ms) : 0 }; this.resume(); });
  }
  cancelWait() { const w = this.waiter; if (w) { this.waiter = null; clearTimeout(w.t); w.res(null); } }
  stop() { this.cancelWait(); this.stream?.getTracks().forEach((t) => t.stop()); this.ctx?.close().catch(() => {}); this.paused = true; }
}
function wavBlob(chunks, sr) {
  let n = 0; chunks.forEach((c) => (n += c.length)); const buf = new ArrayBuffer(44 + n * 2), v = new DataView(buf);
  const w = (o, s) => [...s].forEach((ch, i) => v.setUint8(o + i, ch.charCodeAt(0)));
  w(0, "RIFF"); v.setUint32(4, 36 + n * 2, true); w(8, "WAVEfmt "); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
  v.setUint32(24, sr, true); v.setUint32(28, sr * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true); w(36, "data"); v.setUint32(40, n * 2, true);
  let o = 44; for (const c of chunks) for (let i = 0; i < c.length; i++, o += 2) v.setInt16(o, Math.max(-1, Math.min(1, c[i])) * 32767, true);
  return new Blob([buf], { type: "audio/wav" });
}

/* tones */
let actx;
function tone(freqs, dur, vol = 0.12) {
  try { actx = actx || new (window.AudioContext || window.webkitAudioContext)(); const t = actx.currentTime;
    freqs.forEach((f) => { const o = actx.createOscillator(), g = actx.createGain(); o.frequency.value = f; o.type = "sine"; g.gain.setValueAtTime(vol, t); g.gain.exponentialRampToValueAtTime(0.0001, t + dur); o.connect(g); g.connect(actx.destination); o.start(t); o.stop(t + dur); });
  } catch { /* no audio */ }
}
async function ring(times) { for (let i = 0; i < times; i++) { tone([440, 480], 0.9); await sleep(1500); if (!P.dialing) return; } }

/* say something: on phone, with a subtitle; contact voices are higher pitched */
async function say(text, english, opts = {}) {
  P.hf?.pause(); S.scene?.setMode("speaking");
  const res = await speakWith(text, english, S.lang, opts);
  S.scene?.setMode("idle"); await sleep(250);
  return res;
}
async function speakWith(text, english, lang, { pitch = 1, rate = 0.9 } = {}) {
  if (!("speechSynthesis" in window)) return false;
  const voices = await voicesReady(); const code = SPEECH_CODE[lang] || "en";
  let voice = voices.find((v) => v.lang.toLowerCase().replace("_", "-").startsWith(code + "-in")) || voices.find((v) => v.lang.toLowerCase().startsWith(code));
  let say2 = text, use = lang;
  if (!voice && lang !== "english") {
    if (!P.warned) { P.warned = 1; toast(`This device has no ${LANG_NAME[lang]} voice installed, so spoken replies use English. Everything on screen stays in ${LANG_NAME[lang]}.`, false, 9000); }
    voice = voices.find((v) => v.lang.toLowerCase().startsWith("en-in")) || voices.find((v) => v.lang.toLowerCase().startsWith("en")); say2 = english || text; use = "english";
  }
  return new Promise((res) => {
    speechSynthesis.cancel(); const u = new SpeechSynthesisUtterance(say2); if (voice) u.voice = voice;
    u.lang = voice ? voice.lang : (use === "english" ? "en-IN" : code); u.rate = rate; u.pitch = pitch;
    u.onend = () => res(true); u.onerror = () => res(false); setTimeout(() => res(true), 16000); speechSynthesis.speak(u);
  });
}

const P = { on: false, hf: null, inCall: false, dialing: false, contact: null, secs: 0, timer: 0, log: [], misses: 0, token: 0, cur: null, state: "off" };
const clock = () => new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
const mmss = (s) => String(Math.floor(s / 60)).padStart(2, "0") + ":" + String(s % 60).padStart(2, "0");
const contactFor = (sn) => (sn.contact_type && S.contacts.find((c) => c.contact_type === sn.contact_type)) || null;

function phoneShell() {
  $("#stage").innerHTML = `<div class="phone-wrap">
    <div class="phone" id="phone"><div class="notch"></div>
      <div class="status-bar"><span id="pClock">${clock()}</span><span class="sb-mic" id="pMicDot"></span></div>
      <div class="screen" id="pScreen"></div></div>
    <aside class="live" id="pLive"></aside></div>`;
}
const bars = () => `<div class="eq" id="eq">${Array.from({ length: 21 }, (_, i) => `<i style="--k:${i}"></i>`).join("")}</div>`;
function eqLevel(l) { const el = $("#eq"); if (el) el.style.setProperty("--lv", l.toFixed(2)); }
function setScreen(html, cls = "") { const s = $("#pScreen"); if (!s) return; s.className = "screen " + cls; s.innerHTML = html; }
function renderLive() {
  const l = $("#pLive"); if (!l) return; const t = U(), r = P.cur;
  l.innerHTML = `<h4>${t.live}</h4>` + (r ? `<dl><dt>${t.heard}</dt><dd>${esc(r.heard || "…")}</dd><dt>${t.meaning}</dt><dd>${esc(r.meaning || "")}</dd><dt>${t.conf}</dt><dd><div class="meter"><i style="width:${Math.round((r.conf || 0) * 100)}%"></i></div> ${Math.round((r.conf || 0) * 100)}%</dd><dt>${t.how}</dt><dd>${esc(r.how || "")}</dd></dl>` : `<p class="muted2">${t.wait}</p>`)
    + `<p class="muted2">${t.prompt}: “${esc(sentence("call_meena").text)}”, “${esc(sentence("call_doctor").text)}”</p>`
    + (DEV ? `<details open><summary>DEV: play a sample voice</summary><div class="devgrid">${S.phrases.map((p) => `<button data-p="${p.label}" class="chip">${esc(p.english)}</button>`).join("")}</div></details>` : "");
  $$(".devgrid button", l).forEach((b) => (b.onclick = async () => { try { const r2 = await api(`/api/demo-clip?language=${S.lang}&phrase=${b.dataset.p}`); P.hf?.inject(await r2.blob()); } catch (e) { toast(e.message, true); } }));
}
function homeScreen(statusText) {
  const t = U();
  setScreen(`<div class="home"><p class="time">${clock()}</p><p class="state" id="pState">${esc(statusText || t.listening)}</p>${bars()}
    <ul class="contacts" aria-label="Contacts">${S.contacts.map((c) => `<li><span class="avatar sm">${esc(initial(cname(c)))}</span><span><b>${esc(cname(c))}</b><small>${esc(t.say)}: ${esc(sentence("call_" + (c.contact_type === "shop" ? "medical_shop" : c.contact_type)).text)}</small></span></li>`).join("")}</ul></div>`);
}
function offScreen() {
  const t = U();
  setScreen(`<div class="home off"><p class="time">${clock()}</p><div class="wavelogo">${bars()}</div><button class="startbtn" id="pStart">${ICONS.mic}<span>${esc(t.start)}</span></button><p class="muted2">${esc(t.startNote)}</p></div>`);
  $("#pStart").onclick = startPhone;
}
function confirmScreen(text, emergency) {
  const t = U();
  setScreen(`<div class="home confirm ${emergency ? "em" : ""}"><p class="state">${esc(emergency ? t.emerg.split(".")[0] : t.sure)}</p><p class="big">${esc(text)}</p>${bars()}<p class="state small">${esc(t.yn)}</p>${emergency ? `<div class="yn"><button id="pYes">${esc(t.yes)}</button><button id="pNo" class="no">${esc(t.no)}</button></div>` : ""}</div>`);
  if (emergency) { $("#pYes").onclick = () => { P.forced = "yes"; P.hf?.deliver(new Blob()); }; $("#pNo").onclick = () => { P.forced = "no"; P.hf?.deliver(new Blob()); }; }
}
function callScreen(c, status) {
  setScreen(`<div class="callscr"><span class="avatar lg ${P.dialing ? "pulse" : ""}">${esc(initial(cname(c)))}</span><h3>${esc(cname(c))}</h3><p class="state" id="pCallState">${esc(status)}</p>
    <div class="bubbles" id="pBubbles"></div>${bars()}<button class="hang" id="pHang" aria-label="${esc(U().end)}">${ICONS.phone}</button></div>`);
  $("#pHang").onclick = () => hangUp();
}
function bubble(who, text) {
  const b = $("#pBubbles"); if (!b) return; const d = document.createElement("div"); d.className = "bub " + who; d.textContent = text; b.appendChild(d); b.scrollTop = b.scrollHeight;
}

async function startPhone() {
  try {
    await loadProfile(); await loadPhrases();
    P.hf = new HandsFree((l) => { eqLevel(l); S.scene?.setLevel(l); const d = $("#pMicDot"); if (d) d.classList.toggle("hot", l > 0.15); });
    await P.hf.start();
  } catch (e) { toast(e.message, true, 9000); return; }
  P.on = true; store.set("pk_started", 1); homeScreen(); renderLive();
  await say(U().ready, "Ready. Say whom to call."); mainLoop(++P.token);
}
function stopPhone() { P.token++; P.on = false; P.dialing = false; P.inCall = false; clearInterval(P.timer); P.hf?.stop(); P.hf = null; window.speechSynthesis?.cancel?.(); }

async function recog(blob) {
  const f = fd({ profile_id: S.profile.id }); f.append("audio", blob, blob.type.includes("wav") ? "u.wav" : "u.webm");
  return getJSON("/api/recognize", { method: "POST", form: f });
}
async function askYesNo(token, emergency, question, english) {
  for (let i = 0; i < 3; i++) {
    P.forced = null; await say(question, english);
    if (token !== P.token) return null;
    const blob = await P.hf.waitUtterance(8000); if (token !== P.token) return null;
    if (P.forced) return P.forced;
    if (!blob) continue;
    try {
      const f = fd({ profile_id: S.profile.id }); f.append("audio", blob, "a.wav"); const r = await getJSON("/api/answer", { method: "POST", form: f });
      if (r.answer === "yes" || r.answer === "no") return r.answer;
    } catch { /* ask again */ }
  }
  return "no";
}
const confirmRecord = (hid, ok, label) => { const f = fd({ history_id: hid, confirmed: ok, corrected_label: label || "" }); return api("/api/recognize/confirm", { method: "POST", form: f }).catch(() => {}); };

async function mainLoop(token) {
  while (P.on && token === P.token) {
    const blob = await P.hf.waitUtterance(0); if (!blob || token !== P.token) continue;
    P.state = "thinking"; $("#pState") && ($("#pState").textContent = U().thinking); $("#pCallState") && !P.dialing && ($("#pCallState").textContent = U().thinking); S.scene?.setMode("thinking");
    let r; try { r = await recog(blob); } catch (e) { toast(e.message, true); continue; }
    S.scene?.setMode("idle"); P.state = "idle";
    try { await handle(r, token); } catch (e) { console.error(e); }
    if (token === P.token && !P.inCall) { homeScreen(); renderLive(); } else if (P.inCall) { const s = $("#pCallState"); if (s) s.textContent = fmtCall(); }
  }
}
const fmtCall = () => `${U().connected} · ${mmss(P.secs)}`;

async function handle(r, token) {
  const t = U();
  if (r.status === "no_speech") return;
  if (r.status === "not_understood") { P.misses++; P.cur = { heard: "…", meaning: "", conf: 0, how: t.again }; renderLive(); await say(t.again, "Sorry, I did not catch that. Please say it again."); return; }
  if (r.status === "free") {
    P.cur = { heard: r.transcript, meaning: "", conf: 0.5, how: t.ask }; renderLive();
    confirmScreenIfIdle(r.transcript, false);
    const a = await askYesNo(token, false, `${t.sure}: ${r.transcript}. ${t.yn}`, `I think you said: ${r.transcript}. Say yes or no.`);
    if (a === "yes") { await confirmRecord(r.history_id, false); if (P.inCall) bubble("me", r.transcript); await say(r.transcript, r.transcript); if (P.inCall) { await contactSays(t.freeReply, "Okay, understood."); } }
    else await say(t.cancelled, "Okay, cancelled.");
    return;
  }
  const top = r.predictions[0], sn = sentence(top.label); P.misses = 0;
  const emergency = !!top.always_confirm, confirm = r.action === "confirm";
  P.cur = { heard: sn.text, meaning: top.meaning, conf: top.confidence, how: emergency ? t.emergencyAsk : confirm ? t.ask : t.auto };
  renderLive();
  if (confirm) {
    confirmScreenIfIdle(sn.text, emergency);
    const q = emergency ? t.emerg : `${t.did}: ${sn.text}? ${t.yn}`, qe = emergency ? "Emergency. Shall I call for help? Say yes or no." : `Did you mean: ${top.english}? Say yes or no.`;
    const a = await askYesNo(token, emergency, q, qe); if (token !== P.token) return;
    await confirmRecord(r.history_id, a === "yes");
    if (a !== "yes") { await say(t.cancelled, "Okay, cancelled."); return; }
  } else await confirmRecord(r.history_id, true);
  await act(top, sn, token);
}
function confirmScreenIfIdle(text, emergency) { if (!P.inCall) confirmScreen(text, emergency); }

async function act(top, sn, token) {
  const label = top.label;
  if (label === "end_call") { if (P.inCall) await hangUp(); return; }
  const c = contactFor(top);
  if (c && !P.inCall) { await dial(c, top, token); return; }
  if (c && P.inCall) return;
  // an everyday sentence: say it aloud in a clear voice (and the other person answers if on a call)
  if (P.inCall) bubble("me", sn.text); else { setScreen(`<div class="home said"><p class="state">${esc(U().aloud)}</p><p class="big">${esc(sn.text)}</p>${bars()}</div>`); }
  await say(sn.text, sn.english);
  if (P.inCall && top.reply) await contactSays(top.reply, top.reply_english);
  else if (!P.inCall) await sleep(600);
}
async function contactSays(text, english) {
  bubble("them", text); await say(text, english, { pitch: 1.35, rate: 0.95 });
}
async function dial(c, top, token) {
  const t = U(); P.contact = c; P.dialing = true; callScreen(c, `${t.calling}…`); await sleep(400);
  const ringer = ring(2);
  await ringer; if (token !== P.token || !P.dialing) return;
  P.dialing = false; P.inCall = true; P.secs = 0; tone([880], 0.12); callScreen(c, fmtCall());
  clearInterval(P.timer); P.timer = setInterval(() => { P.secs++; const s = $("#pCallState"); if (s && P.inCall && P.state !== "thinking") s.textContent = fmtCall(); }, 1000);
  const nm = cname(c); await contactSays(CONTACT_HELLO[S.lang](nm), `Hello, ${NAMES[c.contact_type]?.english || c.name} here.`);
  if (token !== P.token) return;
  bubble("me", top.call_text); await say(top.call_text, top.call_english);
  if (top.reply && top.label === "help_emergency") await contactSays(top.reply, top.reply_english);
  else await contactSays(...((s) => [s[S.lang], s.english])({ english: "Tell me, I am listening.", tamil: "சொல்லுங்கள், கேட்கிறேன்.", hindi: "बोलिए, मैं सुन रहा हूँ।" }));
}
async function hangUp() {
  if (!P.inCall && !P.dialing) return; P.dialing = false; P.inCall = false; clearInterval(P.timer); speechSynthesis?.cancel?.(); P.hf?.cancelWait();
  tone([480, 620], 0.35); const t = U(); setScreen(`<div class="callscr"><h3>${esc(cname(P.contact))}</h3><p class="state">${esc(t.ended)} · ${mmss(P.secs)}</p></div>`); await sleep(1400);
}

function renderSpeak() {
  phoneShell(); renderLive();
  if (P.on) { homeScreen(); } else offScreen();
}
async function restartPhoneForLanguage() {
  const was = P.on; stopPhone(); S.profile = null; P.log = []; P.cur = null; P.warned = 0;
  try { await loadProfile(); await loadPhrases(); } catch (e) { toast(e.message, true); }
  renderSpeak(); if (was) { try { await startPhone(); } catch { /* wait for tap */ } }
}


/* ---------- TEACH ---------- */
async function renderTeach() {
  const box = $("#teachBox");
  try { await loadProfile(); } catch (e) { box.innerHTML = `<div class="card">${esc(e.message)}</div>`; return; }
  const prog = (await getJSON("/api/teach/progress?profile_id=" + S.profile.id)).examples;
  box.innerHTML = `<div class="card"><h3>Profile: ${esc(S.profile.name)} </h3>
    <p class="muted">Tap a sentence, then record it. More examples make the guess more reliable.</p>
    <div class="grid teach-grid">${S.phrases.map((p) => `<button class="tile" data-l="${p.label}"><span><b>${esc(p.text)}</b><small>${esc(p.english)}</small></span><span class="count">${prog[p.label] || 0}</span></button>`).join("")}</div></div><div id="teachRec"></div>`;
  $$(".tile", box).forEach((t) => (t.onclick = () => {
    const sn = sentence(t.dataset.l);
    $("#teachRec").innerHTML = `<div class="listen" style="margin-top:28px"><p class="say">Say: “${esc(sn.text)}”</p><div class="orb-anchor"><div class="orb-css"></div><button class="mic" id="tmic"></button></div><p class="hint" id="thint">Tap, say it, tap again.</p>${DEV ? '<button class="btn ghost sm" id="tsim">PLAY A SAMPLE VOICE</button>' : ""}</div>`;
    attachOrb("idle"); $("#teachRec").scrollIntoView({ behavior: "smooth", block: "center" });
    const save = async (blob, name) => {
      try { const f = fd({ profile_id: S.profile.id, phrase_label: sn.label }); f.append("audio", blob, name); await api("/api/teach", { method: "POST", form: f }); toast("Saved. Thank you."); renderTeach(); }
      catch (e) { toast(e.message, true); }
    };
    bindMic($("#tmic"), $("#thint"), (b) => save(b, "teach." + extFor(b)));
    $("#tsim")?.addEventListener("click", async () => { try { const r = await api(`/api/demo-clip?language=${S.lang}&phrase=${sn.label}`); save(await r.blob(), "sim.wav"); } catch (e) { toast(e.message, true); } });
  }));
}

/* ---------- FREE SPEECH ---------- */
function renderFree() {
  $("#freeBox").innerHTML = `<div class="listen"><div class="orb-anchor"><div class="orb-css"></div><button class="mic" id="fmic"></button></div><p class="hint" id="fhint">Tap, say any sentence, tap again.</p></div><div id="freeOut"></div>`;
  attachOrb("idle");
  bindMic($("#fmic"), $("#fhint"), async (blob) => {
    S.scene?.setMode("thinking"); $("#freeOut").innerHTML = `<div class="card"><p>Writing it down…</p></div>`;
    try {
      await loadProfile(); const f = fd({ profile_id: S.profile.id }); f.append("audio", blob, "free." + extFor(blob));
      const r = await getJSON("/api/free-speak", { method: "POST", form: f }); S.scene?.setMode("idle");
      if (!r.available) { $("#freeOut").innerHTML = `<div class="card"><p>${esc(r.message)}</p><textarea class="edit" id="ftext" placeholder="Type your sentence here"></textarea><div class="row"><button class="btn primary" id="fsay">SAY IT ALOUD</button></div></div>`; }
      else $("#freeOut").innerHTML = `<div class="card"><span class="pill">WHAT WHISPER HEARD · EDIT IF NEEDED</span><textarea class="edit" id="ftext">${esc(r.text)}</textarea>
        ${r.nearest ? `<p class="muted">Close to a known sentence: <b>${esc(r.nearest.text)}</b> (${esc(r.nearest.meaning)})</p>` : ""}<p class="note">Best effort. Unclear speech may be misheard, which is why the main flow asks you to confirm.</p><div class="row"><button class="btn primary" id="fsay">SAY IT ALOUD</button></div></div>`;
      $("#fsay").onclick = () => { const t = $("#ftext").value.trim(); if (t) speak(t, t, S.lang); };
    } catch (e) { S.scene?.setMode("idle"); $("#freeOut").innerHTML = ""; toast(e.message, true); }
  });
}

/* ---------- EVALUATION ---------- */
let evalTimer = null;
const barRow = (label, v, cls) => `<div class="bar"><span>${label}</span><div class="track"><i class="${cls}" style="width:${v ?? 0}%"></i></div><b>${v == null ? "n/a" : v + "%"}</b></div>`;
async function renderEval() {
  noOrb(); const box = $("#evalBox"); clearInterval(evalTimer);
  let d; try { d = await getJSON("/api/eval/results"); } catch (e) { box.innerHTML = `<div class="card">${esc(e.message)}</div>`; return; }
  const running = d.status?.status === "running";
  const controls = `<div class="row"><button class="btn primary" id="evq" ${running ? "disabled" : ""}>RUN QUICK EVALUATION (about 2 min)</button><button class="btn dark" id="evf" ${running ? "disabled" : ""}>RUN FULL (about 10-15 min)</button></div>
    ${running ? `<p class="muted" id="evmsg">${esc(d.status.stage)}</p><div class="progress"><i id="evp" style="width:${Math.round((d.status.progress || 0) * 100)}%"></i></div>` : ""}
    ${d.status?.status === "error" ? `<p class="note"><b class="miss">Last run failed:</b> ${esc(d.status.error)}</p>` : ""}`;
  let body = "";
  if (!d.available) body = `<div class="card"><h3>No evaluation has been run yet</h3><p class="muted">This page shows only numbers measured on this machine, never typed in by hand. Run the evaluation to compare my personal model with open-source Whisper on the same sample clips.</p>${controls}</div>`;
  else {
    const sum = d.summary.map((r) => `<h3 style="margin-top:18px">${r.n_taught} example${r.n_taught > 1 ? "s" : ""} taught per sentence</h3>${barRow("My personal model", r.personal_pct, "c1")}${barRow("Whisper + nearest known sentence", r.whisper_closed_pct, "c2")}${barRow("Whisper, open (any speech)", r.whisper_open_pct, "c3")}`).join("");
    const rows = d.cells.map((c) => `<tr><td>${esc(c.speaker)} (${esc(c.severity)})</td><td>${esc(c.language)}</td><td>${c.n_taught}</td><td>${c.personal_pct}%</td><td>${c.whisper_closed_pct ?? "n/a"}${c.whisper_closed_pct == null ? "" : "%"}</td><td>${c.whisper_open_pct ?? "n/a"}${c.whisper_open_pct == null ? "" : "%"}</td><td>${c.tests}</td></tr>`).join("");
    body = `<div class="card"><span class="pill">SAMPLE VOICES</span><h3 style="margin-top:12px">Personal model vs generic Whisper</h3>
      <p class="muted">Measured ${esc(d.generated_at)} on held-out clips never taught. Chance level is ${d.chance_pct}%. Speakers: ${esc(d.speakers.join(", "))}. Languages: ${esc(d.languages.join(", "))}. ${d.quick_run ? "Quick run." : "Full run."} Whisper model: ${esc(d.whisper_model)}${d.whisper_available ? "" : " (NOT available in this run, so no Whisper numbers)"}.</p>
      ${sum}<table class="tbl"><thead><tr><th>Speaker</th><th>Language</th><th>Taught</th><th>Personal</th><th>Whisper+known</th><th>Whisper open</th><th>Test clips</th></tr></thead><tbody>${rows}</tbody></table>
      ${d.notes.map((n) => `<p class="note">${esc(n)}</p>`).join("")}${controls}</div>`;
  }
  box.innerHTML = body;
  $("#evq")?.addEventListener("click", () => startEval(true)); $("#evf")?.addEventListener("click", () => startEval(false));
  if (running) evalTimer = setInterval(async () => {
    try { const st = await getJSON("/api/eval/status"); if (st.status !== "running") { clearInterval(evalTimer); renderEval(); } else { const m = $("#evmsg"), p = $("#evp"); if (m) m.textContent = st.stage; if (p) p.style.width = Math.round(st.progress * 100) + "%"; } } catch { /* keep polling */ }
  }, 2000);
}
async function startEval(quick) { try { await getJSON("/api/eval/run?quick=" + quick, { method: "POST" }); } catch (e) { toast(e.message, true); } renderEval(); }

/* ---------- app-wide language ---------- */
const I18N = {
  english: { home: "Home", speak: "Phone", teach: "Teach more", free: "Free speech", evaluation: "Evaluation", tagline: "A voice that understands you. Speak in your own way and be heard clearly.", start: "START", how: "HOW IT WORKS", howTitle: "Speak. Be understood. Be heard.",
    s1: "1 · Speak", s1p: "Say whom to call or what you need, in your own way.", s2: "2 · Understand", s2p: "A personal model learned from your own voice understands you. Clear voice: done at once.", s3: "3 · Check only if unsure", s3p: "Unclear voice or an emergency: it asks you first, by voice.", s4: "4 · Be heard", s4p: "It places the call and speaks clearly to your family, doctor or shop.", try: "TRY IT NOW", kicker: "INDIA RUNS ON VOICE · PROTOTYPE", teachSub: "Optional. Add more examples of a sentence in your own voice.", freeSub: "Say any sentence. It is written down (best effort). Edit it, then say it aloud." },
  tamil: { home: "முகப்பு", speak: "தொலைபேசி", teach: "மேலும் கற்பிக்க", free: "சுதந்திரப் பேச்சு", evaluation: "மதிப்பீடு", tagline: "உங்களைப் புரிந்துகொள்ளும் குரல். உங்கள் பாணியில் பேசுங்கள், தெளிவாகக் கேட்கப்படுங்கள்.", start: "தொடங்கு", how: "எப்படி வேலை செய்கிறது", howTitle: "பேசுங்கள். புரிந்துகொள்ளப்படுங்கள்.",
    s1: "1 · பேசுங்கள்", s1p: "யாரை அழைக்க வேண்டும், என்ன வேண்டும் என்று உங்கள் பாணியில் சொல்லுங்கள்.", s2: "2 · புரிதல்", s2p: "உங்கள் குரலிலிருந்து கற்ற மாதிரி புரிந்துகொள்ளும். தெளிவாக இருந்தால் உடனே செய்யும்.", s3: "3 · சந்தேகம் இருந்தால் மட்டும்", s3p: "தெளிவில்லாத குரல் அல்லது அவசரம்: முதலில் குரலில் கேட்கும்.", s4: "4 · கேட்கப்படுங்கள்", s4p: "அழைப்பு செய்து குடும்பத்தினரிடம் தெளிவாகப் பேசும்.", try: "இப்போது முயற்சிக்க", kicker: "இந்தியா குரலில் இயங்குகிறது · முன்மாதிரி", teachSub: "விருப்பம். உங்கள் குரலில் மேலும் எடுத்துக்காட்டுகளைச் சேர்க்கவும்.", freeSub: "எந்த வாக்கியமும் சொல்லுங்கள். எழுதப்படும். திருத்தி, சத்தமாகச் சொல்லலாம்." },
  hindi: { home: "होम", speak: "फ़ोन", teach: "और सिखाएँ", free: "खुली बातचीत", evaluation: "मूल्यांकन", tagline: "एक आवाज़ जो आपको समझती है। अपने तरीके से बोलिए, साफ़ सुने जाइए।", start: "शुरू करें", how: "यह कैसे काम करता है", howTitle: "बोलिए। समझे जाइए।",
    s1: "1 · बोलिए", s1p: "किसे फ़ोन करना है या क्या चाहिए, अपने तरीके से बोलिए।", s2: "2 · समझना", s2p: "आपकी अपनी आवाज़ से सीखा मॉडल समझता है। साफ़ आवाज़ पर तुरंत काम।", s3: "3 · शक होने पर ही पूछे", s3p: "आवाज़ साफ़ न हो या आपातकाल हो: पहले आवाज़ से पूछता है।", s4: "4 · सुने जाइए", s4p: "फ़ोन लगाकर परिवार, डॉक्टर या दुकान से साफ़ बोलता है।", try: "अभी आज़माएँ", kicker: "इंडिया रन्स ऑन वॉइस · प्रोटोटाइप", teachSub: "वैकल्पिक। अपनी आवाज़ में वाक्य के और उदाहरण जोड़ें।", freeSub: "कोई भी वाक्य बोलिए। वह लिखा जाएगा। बदलकर ज़ोर से बोल सकते हैं।" },
};
function applyI18n() {
  const T = I18N[S.lang]; document.documentElement.lang = SPEECH_CODE[S.lang];
  $$('.links a').forEach((a) => (a.textContent = T[a.dataset.view]));
  $(".tagline").textContent = T.tagline; $$(".cta .btn")[0].textContent = T.start; $$(".cta .btn")[1].textContent = T.how; $(".kicker").textContent = T.kicker;
  const cards = $$(".step-card"); ["s1", "s2", "s3", "s4"].forEach((k, i) => { $("h3", cards[i]).textContent = T[k]; $("p", cards[i]).textContent = T[k + "p"]; });
  const ht = $("#how h2"); ht.dataset.text = T.howTitle; splitText(ht); if (S.ready) watchSplits(ht.parentElement);
  $("#how .btn").textContent = T.try; $("#view-teach .sub").textContent = T.teachSub; $("#view-free .sub").textContent = T.freeSub;
}

/* ---------- router ---------- */
const VIEWS = ["home", "speak", "teach", "free", "evaluation"];
async function show(view, anchor) {
  VIEWS.forEach((v) => { const el = $("#view-" + v); const on = v === view; if (!on && !el.hidden) $$(".split", el).forEach((n) => n.classList.remove("in")); el.hidden = !on; });
  $$(".links a").forEach((a) => a.classList.toggle("on", a.dataset.view === view));
  window.speechSynthesis?.cancel?.(); noOrb(); if (view !== "speak" && P.on) stopPhone();
  const el = $("#view-" + view); replay(el);
  if (anchor && $("#" + anchor)) $("#" + anchor).scrollIntoView({ behavior: "smooth" }); else window.scrollTo(0, 0);
  try {
    if (view === "speak") { await loadProfile(); await loadPhrases(); renderSpeak(); }
    if (view === "teach") await renderTeach();
    if (view === "free") renderFree();
    if (view === "evaluation") await renderEval();
  } catch (e) { toast(e.message, true, 8000); }
}
function route() {
  const h = (location.hash || "#home").slice(1);
  if (["how", "problem", "honest"].includes(h)) return show("home", h);
  show(VIEWS.includes(h) ? h : "home");
}

/* ---------- splash + boot ---------- */
function endSplash() {
  const sp = $("#splash"); if (!sp || sp.dataset.done) return; sp.dataset.done = 1; store.set("pk_splash", Date.now());
  try { sessionStorage.setItem("pk_splash", "1"); } catch { /* ignore */ }
  sp.classList.add("out"); setTimeout(() => sp.remove(), 800);
  S.ready = true; watchSplits(document);
}
function runSplash() {
  let seen = false; try { seen = sessionStorage.getItem("pk_splash") === "1"; } catch { /* ignore */ }
  const sp = $("#splash"), v = $("#splashVideo");
  if (seen) { sp.remove(); S.ready = true; return; }
  const fallback = () => {
    if (sp.dataset.done || sp.classList.contains("fallback")) return;
    sp.classList.add("fallback"); const b = $(".split", sp); requestAnimationFrame(() => setTimeout(() => b.classList.add("in"), 60)); setTimeout(endSplash, 3000);
  };
  $("#splashSkip").onclick = sp.onclick = endSplash;
  v.addEventListener("ended", endSplash); v.addEventListener("error", fallback);
  v.play().catch(fallback);
  setTimeout(endSplash, 9000);
}

async function boot() {
  $$("[data-ico]").forEach((i) => (i.innerHTML = ICONS[i.dataset.ico] || ""));
  $$(".split").forEach(splitText); buildWaves();
  const sel = $("#langSel"); sel.value = S.lang; applyI18n();
  sel.onchange = async () => { S.lang = sel.value; store.set("pk_lang", S.lang); applyI18n(); if ((location.hash || "").slice(1) === "speak") { await restartPhoneForLanguage(); return; } S.profile = null; await loadPhrases().catch(() => {}); route(); };
  window.addEventListener("hashchange", route);
  window.addEventListener("scroll", () => $("#nav").classList.toggle("solid", window.scrollY > 30), { passive: true });
  const hero = $(".hero-title"); hero.addEventListener("mouseenter", () => { hero.classList.remove("in"); setTimeout(() => hero.classList.add("in"), 60); });
  try { S.scene = initScene($("#bg")); } catch { S.scene = null; }
  if (!S.scene) document.body.classList.add("no-webgl"); else document.body.classList.add("has-webgl");
  loadPhrases().catch(() => {});
  runSplash(); route();
  if (S.ready) watchSplits(document);
}
boot();
