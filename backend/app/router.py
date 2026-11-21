"""Routes understood intents. Confident simple clauses run directly through the (traced) MCP tools — instant, no
planner; multi-step clauses go to the multi-agent planner. A request can do both ("open YouTube and in the
background find the weather"). Every decision is recorded for the trace."""

from __future__ import annotations

import asyncio
import json

from . import approvals, db, devices, intent, sessions
from .events import bus


async def handle(text: str, *, device: str = "", source: str = "text", language: str | None = None) -> dict:
    from . import mcp_tools
    from .supervisor import supervisor
    u = await intent.understand(text, device or devices.active())
    bus.publish("intent.understood", {"text": text, "clauses": [{k: c[k] for k in ("text", "intent", "confidence", "route", "device")}
                                                                 for c in u["clauses"]], "tier": u["tier"], "ms": u["ms"]},
                actor="intent")
    replies, task_ids, background = [], [], []
    plan_parts = []
    for c in u["clauses"]:
        route, slots = c["route"], c["slots"] or {}
        try:
            if route == "plan":
                plan_parts.append(c["text"])
            elif route == "tool:open_on_phone":
                if devices.status() and not devices.is_online("phone"):
                    replies.append(json.loads(mcp_tools.do_on_device(device="phone", instruction=c["text"])).get("note", "Queued for your phone."))
                else:
                    replies.append(await mcp_tools.open_on_phone(app=slots.get("app") or "", search=slots.get("query") or ""))
            elif route == "tool:open_on_laptop":
                goal = f"Open {slots.get('app') or ''}" + (f" and play/search {slots['query']}" if slots.get("query") else "")
                background.append(asyncio.create_task(mcp_tools.open_on_laptop(task=goal.strip())))
                replies.append(f"Opening {slots.get('app') or 'it'} on your laptop.")
            elif route == "tool:browse_in_background":
                r = json.loads(mcp_tools.browse_in_background(task=slots.get("task") or c["text"]))
                task_ids.append(r["task_id"])
                replies.append("Working on that in the background — I'll report back.")
            elif route == "tool:do_on_device":
                r = json.loads(mcp_tools.do_on_device(device=c["device"] or "desktop", instruction=c["text"]))
                task_ids.append(r["task_id"])
                replies.append(r.get("note") or f"Started on your {r['device']}.")
            elif route == "tool:whats_due":
                due = json.loads(mcp_tools.whats_due(days=7))["due"]
                replies.append("Coming up: " + "; ".join(d["what"] for d in due[:4]) if due else "Nothing due in the next week.")
            elif route == "tool:ask_memory":
                from . import memory_ask
                replies.append((await memory_ask.ask(c["text"], language or "en-IN"))["answer"])
            elif route == "tool:remember":
                import re as _re
                fact = _re.sub(r"^\s*(please\s+)?(remember( that| this)?|note( that| this)?|save this|gurthu pettuko|"
                               r"gurtupettuko|yaad rakh(na|o)?)[\s,:-]*", "", c["text"], flags=_re.I).strip() or c["text"]
                replies.append(mcp_tools.remember(fact=fact))
            elif route == "tool:search_web":
                hits = json.loads(await mcp_tools.search_web(query=slots.get("query") or c["text"]))
                replies.append(hits[0]["snippet"] if hits else "I couldn't find anything on that.")
            elif route == "tool:answer_approval":
                pend = db.query("SELECT id, title FROM approvals WHERE status = 'pending' ORDER BY created_at DESC LIMIT 1")
                if pend:
                    approvals.decide(pend[0]["id"], c["intent"] == "approve", note=f"said: {c['text']}")
                    replies.append(("Done — approved: " if c["intent"] == "approve" else "Okay, not doing: ") + pend[0]["title"])
                else:
                    replies.append("There's nothing waiting for your OK right now.")
            elif route == "tool:cancel":
                act = db.query("SELECT id FROM tasks WHERE status IN ('CREATED','PLANNING','RUNNING','SYNTHESIZING') "
                               "ORDER BY created_at DESC LIMIT 1")
                if act:
                    supervisor.cancel(act[0]["id"])
                replies.append("Stopped." if act else "Nothing is running.")
            elif route == "reply":
                replies.append("Hi! What can I do for you?")
            else:
                plan_parts.append(c["text"])
        except Exception as e:
            replies.append(f"Couldn't do “{c['text']}”: {e}")
    plan_task = None
    if plan_parts:
        plan_task = supervisor.submit(" and ".join(plan_parts), source=source, language=language, origin_device=device or None)
        task_ids.append(plan_task["id"])
        replies.append("On it — my agents are working on that.")
    return {"understood": u, "reply": " ".join(r for r in replies if r).strip(), "task_ids": task_ids,
            "plan_task": plan_task}


def record_quick_task(text: str, reply: str, u: dict, device: str) -> dict:
    """Fast-path requests still appear in Activity/trace as a completed task."""
    ts = db.now()
    t = {"id": db.new_id("task"), "instruction": text, "language": "en-IN", "source": "quick", "status": "COMPLETED",
         "plan": {"intent": [c["intent"] for c in u["clauses"]]}, "error": None, "created_at": ts, "updated_at": ts,
         "result": {"spoken": reply, "details_markdown": reply, "agents": [], "artifacts": [], "follow_ups": [],
                    "routed": [{k: c[k] for k in ("intent", "route", "device")} for c in u["clauses"]]},
         "session_id": sessions.current_id(), "origin_device": device or None, "target_device": None}
    db.insert("tasks", t)
    bus.publish("task.completed", t["result"], task_id=t["id"])
    return t
