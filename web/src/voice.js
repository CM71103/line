// Push-to-talk + spoken replies, with an audio level for the Thread. Uses the backend's /voice/* (OpenAI or Sarvam).
import { BASE, NATIVE, headers } from "./api.js";

let ac;
const ctx = () => (ac ||= new (window.AudioContext || window.webkitAudioContext)());

// Inside the Android app the microphone, transcription and levels come from the native bridge.
function nativeRecording(onLevel) {
  let finish;
  window.__native = {
    ...(window.__native || {}),
    level: (l) => onLevel(Math.min(1, Number(l) || 0)),
    transcribing: () => {},
    transcript: (p) => finish?.(typeof p === "string" ? JSON.parse(p) : p),
    callState: () => {},
    refresh: () => {},
  };
  NATIVE.startListening();
  return Promise.resolve(() => new Promise((resolve) => { finish = resolve; NATIVE.stopListening(); }));
}

export async function startRecording(onLevel) {
  await ctx().resume();
  if (NATIVE) return nativeRecording(onLevel);
  const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
  const rec = new MediaRecorder(stream);
  const chunks = [];
  rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
  const an = ctx().createAnalyser();
  an.fftSize = 1024;
  ctx().createMediaStreamSource(stream).connect(an);
  const buf = new Uint8Array(an.fftSize);
  let alive = true;
  (function loop() {
    if (!alive) return onLevel(0);
    an.getByteTimeDomainData(buf);
    let s = 0;
    for (const v of buf) s += (v - 128) ** 2;
    onLevel(Math.min(1, Math.sqrt(s / buf.length) / 40));
    requestAnimationFrame(loop);
  })();
  rec.start();
  return () =>
    new Promise((resolve) => {
      rec.onstop = () => {
        alive = false;
        stream.getTracks().forEach((t) => t.stop());
        resolve(new Blob(chunks, { type: rec.mimeType || "audio/webm" }));
      };
      rec.stop();
    });
}

export async function transcribe(blob) {
  const fd = new FormData();
  fd.append("audio", blob, blob.type.includes("mp4") ? "speech.mp4" : "speech.webm");
  const r = await fetch(BASE + "/api/v1/voice/transcribe", {
    method: "POST", body: fd, headers: headers(), signal: AbortSignal.timeout(20000),
  });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.status);
  return r.json();
}

let playing = null, generation = 0;
export function stopSpeaking() {                 // a new request or the mic cuts the answer off
  generation++;
  try { playing?.stop(); } catch { /* already finished */ }
  playing = null;
  if ("speechSynthesis" in window) speechSynthesis.cancel();
}

export async function speak(text, onLevel, onEnd, lang = "en-IN") {
  const mine = ++generation;
  try {
    const r = await fetch(BASE + "/api/v1/voice/speak", {
      method: "POST",
      headers: headers({ "content-type": "application/json" }),
      body: JSON.stringify({ text, language: lang }),
      signal: AbortSignal.timeout(12000),
    });
    if (!r.ok) throw new Error("no tts");
    const audio = await ctx().decodeAudioData(await r.arrayBuffer());
    if (mine !== generation) { onEnd(); return; }          // stopped while the audio was being made
    const src = ctx().createBufferSource();
    playing = src;
    const an = ctx().createAnalyser();
    an.fftSize = 1024;
    src.buffer = audio;
    src.connect(an);
    an.connect(ctx().destination);
    const buf = new Uint8Array(an.fftSize);
    let on = true;
    src.onended = () => {
      on = false;
      onLevel(0);
      onEnd();
    };
    (function loop() {
      if (!on) return;
      an.getByteTimeDomainData(buf);
      let s = 0;
      for (const v of buf) s += (v - 128) ** 2;
      onLevel(Math.min(1, Math.sqrt(s / buf.length) / 40));
      requestAnimationFrame(loop);
    })();
    src.start();
  } catch {
    if ("speechSynthesis" in window) {
      const u = new SpeechSynthesisUtterance(text);
      u.lang = lang;
      u.onend = u.onerror = onEnd;
      speechSynthesis.speak(u);
    } else onEnd();
  }
}
