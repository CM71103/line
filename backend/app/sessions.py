"""One conversation, shared across phone and desktop.

A session is the running conversation with Unequal no matter which device you speak from. Every user/assistant turn
and every tool call is recorded with the device it came from, so a task queued from the phone ("do this on my PC
tonight") carries exactly what was said, and the trace page can replay the whole session."""

from __future__ import annotations

import asyncio
import logging
from threading import RLock

from . import db

IDLE_ROLLOVER_S = 3 * 3600   # a new session starts after 3 hours of silence
_lock = RLock()
log = logging.getLogger("equal.memory")


def current(create: bool = True) -> dict | None:
    with _lock:
        rows = db.query("SELECT * FROM sessions ORDER BY last_active DESC LIMIT 1")
        session = rows[0] if rows else None
        now = db.now()
        if not create or (session and now - session["last_active"] < IDLE_ROLLOVER_S):
            return session
        return db.insert("sessions", {"id": db.new_id("ses"), "started_at": now, "last_active": now,
                                      "devices": [], "title": ""})


def current_id() -> str:
    return current()["id"]  # type: ignore[index]


def touch(device: str | None = None) -> dict:
    with _lock:
        s = current()
        devices = list(s["devices"] or [])
        if device and device not in devices:
            devices.append(device)
        fields = {"last_active": db.now(), "devices": devices}
        db.update("sessions", "id", s["id"], fields)
        return {**s, **fields}


def add_turn(role: str, text: str, device: str = "", meta: dict | None = None, *, session_id: str | None = None) -> dict:
    text = (text or "").strip()
    with _lock:
        s = (db.get("sessions", "id", session_id) if session_id else None) or touch(device or None)
        row = {"session_id": s["id"], "role": role, "device": device, "text": text, "meta": meta or {}, "ts": db.now()}
        if text:
            db.insert("session_turns", row)
            if role == "user" and not s["title"]:
                db.update("sessions", "id", s["id"], {"title": text[:80]})
    from .events import bus
    bus.publish("session.turn", {"role": role, "device": device, "text": text[:500]}, actor=role, session_id=s["id"])
    if role == "user" and text:   # learn from what the user said, in the background (never slows the reply)
        try:
            from . import knowledge
            loop = asyncio.get_running_loop()
            ctx = transcript_text(s["id"], 8)
            loop.create_task(_safe_extract(knowledge, text, device, s["id"], ctx))
        except RuntimeError:
            pass
    return row


async def _safe_extract(knowledge, text, device, session_id, ctx):
    try:
        await knowledge.extract_turn(text, device=device, session_id=session_id, context=ctx)
    except Exception as e:  # memory extraction must never break the conversation
        log.warning("extraction failed: %s", e)


def transcript(session_id: str | None = None, last: int = 40) -> list[dict]:
    sid = session_id or current_id()
    rows = db.query("SELECT * FROM session_turns WHERE session_id = ? ORDER BY seq DESC LIMIT ?", [sid, last])
    return list(reversed(rows))


def transcript_text(session_id: str | None = None, last: int = 30) -> str:
    return "\n".join(f"{t['role']} ({t['device'] or 'unknown device'}): {t['text']}" for t in transcript(session_id, last)
                     if t["role"] in ("user", "assistant"))


def list_sessions(limit: int = 20) -> list[dict]:
    return db.query("SELECT * FROM sessions ORDER BY last_active DESC LIMIT ?", [limit])
