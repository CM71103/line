"""Indic voice I/O via Sarvam: Saaras STT (auto language detection, code-mixed Telugu/Hindi/English) and Bulbul TTS.

Harness improvement for Indian names: the user's contact names and aliases are passed to STT as `keyterms`,
so "Raj", "Priya garu", "Ankit" are transcribed as the actual people in their life."""

from __future__ import annotations

import base64
import json
import logging

import httpx

from . import memory, names
from .config import settings

log = logging.getLogger("equal.voice")
BASE = "https://api.sarvam.ai"
TTS_LANGS = {"bn-IN", "en-IN", "gu-IN", "hi-IN", "kn-IN", "ml-IN", "mr-IN", "od-IN", "pa-IN", "ta-IN", "te-IN"}


class VoiceUnavailable(RuntimeError):
    pass


def keyterms(limit: int = 50) -> list[str]:
    terms: list[str] = []
    for e in memory.list_entities():
        for n in [e["canonical_name"], *e["aliases"]]:
            n = n.strip()
            if n and len(n) <= 64 and n not in terms:
                terms.append(n)
    return terms[:limit]


async def transcribe(audio: bytes, filename: str, content_type: str, language: str | None = None,
                     use_keyterms: bool = True, correct: bool | None = None) -> dict:
    """use_keyterms: bias Saaras with contact names. correct: snap names to contacts afterwards (defaults to use_keyterms)."""
    correct = use_keyterms if correct is None else correct
    if not settings.sarvam_api_key:
        raise VoiceUnavailable("SARVAM_API_KEY not configured")
    data = {"model": settings.sarvam_stt_model, "mode": settings.sarvam_stt_mode,
            "language_code": language or "unknown"}
    terms = keyterms() if use_keyterms and settings.sarvam_stt_model.endswith("v4") else []
    if terms:
        data["keyterms"] = json.dumps(terms, ensure_ascii=False)
    async with httpx.AsyncClient(timeout=60) as client:
        r = await client.post(f"{BASE}/speech-to-text", headers={"api-subscription-key": settings.sarvam_api_key},
                              data=data, files={"file": (filename, audio, content_type)})
        if r.status_code >= 400 and terms:
            log.warning("STT with keyterms failed (%s), retrying without: %s", r.status_code, r.text[:200])
            data.pop("keyterms")
            r = await client.post(f"{BASE}/speech-to-text", headers={"api-subscription-key": settings.sarvam_api_key},
                                  data=data, files={"file": (filename, audio, content_type)})
        if r.status_code >= 400:
            raise VoiceUnavailable(f"Sarvam STT {r.status_code}: {r.text[:300]}")
        body = r.json()
    raw = body.get("transcript", "").strip()
    out = {"raw_text": raw, "text": raw, "language_code": body.get("language_code") or language or "en-IN",
           "language_probability": body.get("language_probability"), "keyterms_used": len(terms),
           "model": settings.sarvam_stt_model, "names": []}
    if correct:  # the full harness: also snap misheard names to real contacts
        corrected, hits = names.find_names(raw)
        out["text"] = corrected
        out["names"] = [{"span": h.span, "matched": h.matched, "candidates": h.names, "entity_ids": h.entity_ids,
                         "ambiguous": h.ambiguous, "corrected_to": h.replacement, "score": h.score} for h in hits]
    return out


async def speak(text: str, language: str) -> bytes:
    """Return WAV bytes for `text` in `language` (falls back to en-IN if the language has no TTS voice)."""
    if not settings.sarvam_api_key:
        raise VoiceUnavailable("SARVAM_API_KEY not configured")
    lang = language if language in TTS_LANGS else "en-IN"
    payload = {"text": text[:2400], "language_code": lang, "model": settings.sarvam_tts_model, "pace": 1.05,
               "speech_sample_rate": 24000}
    if settings.sarvam_tts_speaker:
        payload["speaker"] = settings.sarvam_tts_speaker
    headers = {"api-subscription-key": settings.sarvam_api_key}
    async with httpx.AsyncClient(timeout=60) as client:
        r = await client.post(f"{BASE}/text-to-speech", headers=headers, json=payload)
        if r.status_code == 422 or (r.status_code == 400 and "language" in r.text):
            # older API versions named the field target_language_code
            payload["target_language_code"] = payload.pop("language_code")
            r = await client.post(f"{BASE}/text-to-speech", headers=headers, json=payload)
        if r.status_code >= 400:
            raise VoiceUnavailable(f"Sarvam TTS {r.status_code}: {r.text[:300]}")
        audios = r.json().get("audios") or []
    if not audios:
        raise VoiceUnavailable("Sarvam TTS returned no audio")
    return base64.b64decode(audios[0])
