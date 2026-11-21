"""Personal context (PRD section 7): profile, entities, memories, retrieval and entity resolution.

Governance rules implemented here:
- every memory has a source, timestamp and confidence;
- task-derived facts are only *proposed* — they become active when the user confirms;
- conflicting facts are surfaced (a new proposal referencing the old one), never silently overwritten;
- retrieval returns only what is relevant to the query.
"""

from __future__ import annotations

import difflib
import math
import re
from typing import Any

from . import db

_WORD = re.compile(r"[\wऀ-෿]+", re.UNICODE)
_STOP = {"the", "a", "an", "to", "of", "and", "or", "for", "in", "on", "at", "is", "are", "my", "me", "i", "it",
         "with", "what", "who", "how", "please", "can", "you", "this", "that", "from", "about", "be", "do",
         "send", "make", "get", "tell", "ask", "call", "check", "find"}


def tokens(text: str) -> list[str]:
    return [t for t in (w.lower() for w in _WORD.findall(text or "")) if t not in _STOP and len(t) > 1]


# ---- entities -------------------------------------------------------------------

def list_entities(type: str | None = None) -> list[dict]:
    if type:
        return db.query("SELECT * FROM entities WHERE type = ? ORDER BY canonical_name", [type])
    return db.query("SELECT * FROM entities ORDER BY type, canonical_name")


def upsert_entity(*, type: str, canonical_name: str, aliases: list[str] | None = None,
                  identifiers: dict | None = None, relationship: str = "", notes: str = "",
                  source: str = "user", entity_id: str | None = None) -> dict:
    existing = None
    if entity_id:
        existing = db.get("entities", "id", entity_id)
    elif identifiers and identifiers.get("phone"):
        phone = normalize_phone(identifiers["phone"])
        for e in list_entities(type):
            if normalize_phone((e["identifiers"] or {}).get("phone", "")) == phone:
                existing = e
                break
    ts = db.now()
    if existing:
        merged_aliases = sorted(set(existing["aliases"]) | set(aliases or []))
        merged_ids = {**existing["identifiers"], **(identifiers or {})}
        db.update("entities", "id", existing["id"], {
            "canonical_name": canonical_name or existing["canonical_name"], "aliases": merged_aliases,
            "identifiers": merged_ids, "relationship": relationship or existing["relationship"],
            "notes": notes or existing["notes"], "updated_at": ts})
        return db.get("entities", "id", existing["id"])  # type: ignore[return-value]
    row = {"id": entity_id or db.new_id("ent"), "type": type, "canonical_name": canonical_name,
           "aliases": aliases or [], "identifiers": identifiers or {}, "relationship": relationship,
           "notes": notes, "source": source, "created_at": ts, "updated_at": ts}
    db.insert("entities", row)
    return row


def normalize_phone(p: str) -> str:
    digits = re.sub(r"\D", "", p or "")
    if len(digits) == 10:
        digits = "91" + digits
    return digits


def resolve_person(name: str) -> list[dict]:
    """Return every plausible candidate for a spoken/written name, best first. Never guesses."""
    q = name.strip().lower()
    if not q:
        return []
    scored: list[tuple[float, dict]] = []
    for e in list_entities("person"):
        names = [e["canonical_name"], *e["aliases"]]
        best = 0.0
        for n in names:
            n_l = n.lower()
            first = n_l.split()[0] if n_l.split() else n_l
            if q == n_l:
                best = max(best, 1.0)
            elif q == first or q in n_l.split():
                best = max(best, 0.9)
            elif n_l.startswith(q) or q in n_l:
                best = max(best, 0.75)
            else:
                best = max(best, difflib.SequenceMatcher(None, q, n_l).ratio() * 0.8,
                           difflib.SequenceMatcher(None, q, first).ratio() * 0.85)
        if best >= 0.62:
            scored.append((best, e))
    scored.sort(key=lambda x: -x[0])
    if scored and scored[0][0] == 1.0:  # exact full-name match wins outright
        exact = [e for s, e in scored if s == 1.0]
        if len(exact) == 1:
            return exact
    return [dict(e, match_score=round(s, 2)) for s, e in scored]


# ---- memories -------------------------------------------------------------------

def add_memory(content: str, *, category: str = "semantic", source: str = "user", entity_id: str | None = None,
               confidence: float = 1.0, status: str = "active", sensitive: bool = False,
               meta: dict | None = None, occurred_at: float | None = None) -> dict:
    ts = db.now()
    row = {"id": db.new_id("mem"), "category": category, "content": content.strip(), "entity_id": entity_id,
           "source": source, "confidence": confidence, "status": status, "sensitive": int(sensitive),
           "meta": meta or {}, "occurred_at": occurred_at or ts, "created_at": ts, "updated_at": ts}
    db.insert("memories", row)
    return row


def propose_memory(content: str, *, source: str, category: str = "semantic", entity_id: str | None = None,
                   confidence: float = 0.7, meta: dict | None = None) -> dict:
    conflicts = find_conflicts(content, entity_id)
    meta = {**(meta or {}), "conflicts_with": [c["id"] for c in conflicts]}
    return add_memory(content, category=category, source=source, entity_id=entity_id,
                      confidence=confidence, status="proposed", meta=meta)


def find_conflicts(content: str, entity_id: str | None) -> list[dict]:
    """Active memories about the same entity that look like they describe the same attribute."""
    if not entity_id:
        return []
    new_t = set(tokens(content))
    out = []
    for m in db.query("SELECT * FROM memories WHERE entity_id = ? AND status = 'active'", [entity_id]):
        overlap = len(new_t & set(tokens(m["content"]))) / max(1, len(new_t))
        if 0.4 <= overlap < 0.95:
            out.append(m)
    return out


def set_memory_status(memory_id: str, status: str) -> dict | None:
    db.update("memories", "id", memory_id, {"status": status, "updated_at": db.now()})
    return db.get("memories", "id", memory_id)


def edit_memory(memory_id: str, content: str) -> dict | None:
    db.update("memories", "id", memory_id, {"content": content, "source": "user", "confidence": 1.0,
                                            "updated_at": db.now()})
    return db.get("memories", "id", memory_id)


def list_memories(status: str | None = "active", category: str | None = None, limit: int = 200) -> list[dict]:
    sql, params = "SELECT * FROM memories WHERE 1=1", []
    if status:
        sql += " AND status = ?"
        params.append(status)
    if category:
        sql += " AND category = ?"
        params.append(category)
    sql += " ORDER BY COALESCE(occurred_at, created_at) DESC LIMIT ?"
    params.append(limit)
    return db.query(sql, params)


def search(query: str, limit: int = 12, include_sensitive: bool = False) -> list[dict]:
    """Lightweight keyword retrieval with a recency prior (PRD 7.3: SQLite + keyword first)."""
    q = set(tokens(query))
    if not q:
        return []
    entity_names = {e["id"]: " ".join([e["canonical_name"], *e["aliases"]]) for e in list_entities()}
    now = db.now()
    scored = []
    for m in list_memories("active", limit=5000):
        if m["sensitive"] and not include_sensitive:
            continue
        doc = tokens(m["content"] + " " + entity_names.get(m["entity_id"] or "", "") + " " + m["category"])
        if not doc:
            continue
        hits = sum(1 for t in doc if t in q) + sum(0.5 for t in q for d in set(doc) if len(t) > 3 and d.startswith(t) and d != t)
        if hits <= 0:
            continue
        age_days = max(0.0, (now - (m["occurred_at"] or m["created_at"])) / 86400)
        score = hits / math.sqrt(len(doc)) + 0.3 * math.exp(-age_days / 14) + 0.2 * m["confidence"]
        scored.append((score, m))
    scored.sort(key=lambda x: -x[0])
    return [dict(m, score=round(s, 3)) for s, m in scored[:limit]]


def context_snapshot(query: str, limit: int = 12) -> dict[str, Any]:
    """What the supervisor sees: profile, known people (names + relationship only) and relevant memories."""
    people = [{"id": e["id"], "name": e["canonical_name"], "aliases": e["aliases"], "relationship": e["relationship"],
               "has_phone": bool((e["identifiers"] or {}).get("phone"))}
              for e in list_entities("person")]
    others = [{"id": e["id"], "type": e["type"], "name": e["canonical_name"], "notes": e["notes"][:200]}
              for e in list_entities() if e["type"] != "person"]
    mems = [{"id": m["id"], "category": m["category"], "content": m["content"], "source": m["source"]}
            for m in search(query, limit)]
    return {"profile": db.get_profile(), "people": people, "other_entities": others, "relevant_memories": mems}
