"""Event bus. Every event is persisted (the audit log, PRD 13.5) and fanned out to live subscribers
(WebSocket clients on the phone). Subscribers can listen to one task or to everything ("*")."""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from typing import Any

from . import db

log = logging.getLogger("equal.events")


class EventBus:
    def __init__(self) -> None:
        self._subs: dict[str, set[asyncio.Queue]] = defaultdict(set)

    def subscribe(self, channel: str = "*") -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=1000)
        self._subs[channel].add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue, channel: str = "*") -> None:
        self._subs[channel].discard(q)

    def publish(self, type: str, data: dict[str, Any] | None = None, *, task_id: str | None = None,
                agent_id: str | None = None, actor: str = "supervisor", session_id: str | None = None) -> dict:
        if session_id is None:
            session_id = _session_for(task_id)
        event = {
            "id": db.new_id("evt"),
            "task_id": task_id,
            "agent_id": agent_id,
            "actor": actor,
            "type": type,
            "data": data or {},
            "ts": db.now(),
            "session_id": session_id,
        }
        try:
            db.insert("events", dict(event))
        except Exception:  # never let auditing take down execution
            log.exception("failed to persist event %s", type)
        targets = set(self._subs.get("*", set()))
        if task_id:
            targets |= self._subs.get(task_id, set())
        for q in targets:
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                pass  # slow client; it can re-sync from /events
        log.info("[%s] %s %s", task_id or "-", type, agent_id or "")
        return event


_task_session: dict[str, str] = {}


def _session_for(task_id: str | None) -> str | None:
    """Every event belongs to a session (for the trace page): the task's session, else the current one."""
    try:
        if task_id:
            if task_id not in _task_session:
                row = db.get("tasks", "id", task_id)
                if row and row.get("session_id"):
                    _task_session[task_id] = row["session_id"]
            if task_id in _task_session:
                return _task_session[task_id]
        from . import sessions
        s = sessions.current(create=False)
        return s["id"] if s else None
    except Exception:
        return None


bus = EventBus()


def task_events(task_id: str, after_seq: int = 0) -> list[dict]:
    return db.query("SELECT * FROM events WHERE task_id = ? AND seq > ? ORDER BY seq", [task_id, after_seq])
