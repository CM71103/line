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
                agent_id: str | None = None, actor: str = "supervisor") -> dict:
        event = {
            "id": db.new_id("evt"),
            "task_id": task_id,
            "agent_id": agent_id,
            "actor": actor,
            "type": type,
            "data": data or {},
            "ts": db.now(),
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


bus = EventBus()


def task_events(task_id: str, after_seq: int = 0) -> list[dict]:
    return db.query("SELECT * FROM events WHERE task_id = ? AND seq > ? ORDER BY seq", [task_id, after_seq])
