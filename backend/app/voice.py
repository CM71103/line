"""Push-to-talk voice I/O with OpenAI or Sarvam and local contact-name correction.

Harness improvement for Indian names: the user's contact names and aliases are passed to STT as `keyterms`,
so "Raj", "Priya garu", "Ankit" are transcribed as the actual people in their life."""

from __future__ import annotations

import base64
import json
import logging

import httpx
from openai import AsyncOpenAI, OpenAIError

from . import memory, names
from .config import settings
from .persona import TTS_STYLE, address_boss

log = logging.getLogger("equal.voice")
BASE = "https://api.sarvam.ai"
TTS_LANGS = {"bn-IN", "en-IN", "gu-IN", "hi-IN", "kn-IN", "ml-IN", "mr-IN", "od-IN", "pa-IN", "ta-IN", "te-IN"}


_openai_client: AsyncOpenAI | None = None


class VoiceUnavailable(RuntimeError):
    pass


def _openai(timeout: float) -> AsyncOpenAI:
    global _openai_client
    if _openai_client is None:
        _openai_client = AsyncOpenAI(api_key=settings.openai_api_key, max_retries=0)
    return _openai_client.with_options(timeout=timeout)


async def close() -> None:
    global _openai_client
    if _openai_client is not None:
        await _openai_client.close()
        _openai_client = None


def configured() -> bool:
    if settings.voice_provider == "openai":
        return bool(settings.openai_api_key)
    return settings.voice_provider == "sarvam" and bool(settings.sarvam_api_key)


def keyterms(limit: int = 50) -> list[str]:
    terms: list[str] = []
    for e in memory.list_entities():
        for n in [e["canonical_name"], *e["aliases"]]:
            n = n.strip()
            if n and len(n) <= 64 and n not in terms:
                terms.append(n)
    return terms[:limit]


async def transcribe(audio: bytes, filename: str, content_type: str, language: str | None = None,
                     use_keyterms: bool = True, correct: bool | None = None, timeout: float = 45) -> dict:
    """Optionally use contact names as hints and correct recognized names locally."""
    correct = use_keyterms if correct is None else correct
    if not configured():
        raise VoiceUnavailable(f"Voice provider {settings.voice_provider} is not configured")
    if settings.voice_provider == "openai":
        terms = keyterms() if use_keyterms else []
        options = {"prompt": ", ".join(terms)} if terms else {}
        if language and language.lower() not in {"auto", "unknown"}:
            options["language"] = language.split("-")[0].lower()
        try:
            transcript = await _openai(timeout).audio.transcriptions.create(
                model=settings.openai_stt_model, file=(filename, audio, content_type), **options)
        except OpenAIError as exc:
            raise VoiceUnavailable(_openai_failure(exc)) from exc
        raw = transcript.text.strip()
        detected = language if language and language.lower() not in {"auto", "unknown"} else _script_language(raw)
        return _transcript(raw, detected, None, len(terms), settings.openai_stt_model, correct)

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
    return _transcript(body.get("transcript", "").strip(), body.get("language_code") or language or "en-IN",
                       body.get("language_probability"), len(terms), settings.sarvam_stt_model, correct)


def _script_language(text: str) -> str:
    if any("\u0c00" <= char <= "\u0c7f" for char in text):
        return "te-IN"
    if any("\u0900" <= char <= "\u097f" for char in text):
        return "hi-IN"
    return "en-IN"


def _openai_failure(exc: OpenAIError) -> str:
    status = getattr(exc, "status_code", None)
    return f"OpenAI audio request failed (HTTP {status})" if status else "OpenAI audio service could not be reached"


def _transcript(raw: str, language: str, probability: float | None, terms: int, model: str, correct: bool) -> dict:
    out = {"raw_text": raw, "text": raw, "language_code": language,
           "language_probability": probability, "keyterms_used": terms, "model": model, "names": []}
    if correct:  # the full harness: also snap misheard names to real contacts
        corrected, hits = names.find_names(raw)
        out["text"] = corrected
        out["names"] = [{"span": h.span, "matched": h.matched, "candidates": h.names, "entity_ids": h.entity_ids,
                         "ambiguous": h.ambiguous, "corrected_to": h.replacement, "score": h.score} for h in hits]
    return out


async def speak(text: str, language: str, *, timeout: float = 45) -> bytes:
    """Return WAV audio in the language of the supplied text."""
    if not configured():
        raise VoiceUnavailable(f"Voice provider {settings.voice_provider} is not configured")
    text = address_boss(text)[:2400]
    if settings.voice_provider == "openai":
        style = {"instructions": TTS_STYLE} if settings.openai_tts_model not in {"tts-1", "tts-1-hd"} else {}
        try:
            audio = await _openai(timeout).audio.speech.create(
                model=settings.openai_tts_model, voice=settings.openai_tts_voice,
                input=text, response_format="wav", **style)
            return audio.content
        except OpenAIError as exc:
            raise VoiceUnavailable(_openai_failure(exc)) from exc
    lang = language if language in TTS_LANGS else "en-IN"
    payload = {"text": text, "language_code": lang, "model": settings.sarvam_tts_model, "pace": 1.05,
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
