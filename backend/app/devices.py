"""Devices: which of the user's devices are online, which one they are using right now, and tasks waiting for a
device that is offline.

"Do this on my PC" from the phone while the laptop is closed -> the task is QUEUED for the desktop with the session
context. When the desktop checks in again, Unequal asks for approval to run the pending tasks; approved tasks start,
declined ones are cancelled. Nothing runs on a device without the user seeing it first."""

from __future__ import annotations

import asyncio

from . import approvals, db
from .events import bus

ONLINE_WINDOW_S = 75
CAPS = {
    "phone": ["open_apps", "read_screen", "tap_type", "notifications", "sms_calls_contacts", "calendar", "voice"],
    "desktop": ["visible_browser", "headless_browser", "documents", "screen_stream", "notifications_bar", "voice"],
}
_last_active: dict[str, str] = {"device": ""}   # the device the user most recently spoke/typed from


def hello(device_id: str, info: dict | None = None) -> dict:
    kind = device_id if device_id in CAPS else "desktop"
    was_online = is_online(device_id)
    row = db.get("devices", "id", device_id)
    values = {"kind": kind, "name": (info or {}).get("model") or (info or {}).get("name") or kind,
              "info": info or {}, "last_seen": db.now(), "capabilities": CAPS.get(kind, [])}
    if row:
        db.update("devices", "id", device_id, values)
    else:
        db.insert("devices", {"id": device_id, **values})
    if not was_online:
        bus.publish("device.online", {"device": device_id, "name": values["name"]}, actor=device_id)
        _offer_pending(device_id)
    return status(device_id)


def is_online(device_id: str) -> bool:
    row = db.get("devices", "id", device_id)
    return bool(row and db.now() - row["last_seen"] < ONLINE_WINDOW_S)


def status(device_id: str | None = None) -> dict:
    rows = [db.get("devices", "id", device_id)] if device_id else db.query("SELECT * FROM devices")
    out = {}
    for r in rows:
        if not r:
            continue
        out[r["id"]] = {"online": db.now() - r["last_seen"] < ONLINE_WINDOW_S, "name": r["name"],
                        "last_seen": r["last_seen"], "capabilities": r["capabilities"]}
    return out if not device_id else out.get(device_id, {"online": False})


def set_active(device: str) -> None:
    if device:
        _last_active["device"] = device


def active() -> str:
    return _last_active["device"]


def pending_for(device_id: str) -> list[dict]:
    return db.query("SELECT * FROM tasks WHERE target_device = ? AND status = 'WAITING_DEVICE' ORDER BY created_at",
                    [device_id])


def queue(instruction: str, device_id: str, *, session_id: str, origin_device: str, context: str) -> dict:
    """Park a task until `device_id` is online (and the user approves running it there)."""
    ts = db.now()
    task = {"id": db.new_id("task"), "instruction": instruction.strip(), "language": "en-IN", "source": "queued",
            "status": "WAITING_DEVICE", "plan": None, "result": None, "error": None, "created_at": ts, "updated_at": ts,
            "session_id": session_id, "origin_device": origin_device, "target_device": device_id}
    db.insert("tasks", task)
    db.update("tasks", "id", task["id"], {"result": {"queued_context": context[-4000:]}})
    bus.publish("task.queued", {"instruction": instruction, "target_device": device_id, "origin_device": origin_device},
                task_id=task["id"], actor=origin_device or "user")
    if is_online(device_id):
        _offer_pending(device_id)
    return task


def _offer_pending(device_id: str) -> None:
    """Device just came online with queued work: ask the user once, then run or cancel."""
    pending = pending_for(device_id)
    if not pending:
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    loop.create_task(_ask_and_run(device_id, pending))


async def _ask_and_run(device_id: str, pending: list[dict]) -> None:
    from .supervisor import supervisor
    titles = [t["instruction"] for t in pending]
    first = pending[0]
    try:
        decision = await approvals.request(
            task_id=first["id"], agent_id=None, kind="approval", action_type="device.run_pending", risk="medium",
            title=f"{len(pending)} task(s) waiting for your {device_id} — run them now?",
            target=device_id, payload={"tasks": titles, "message": "\n".join(f"• {t}" for t in titles)},
            timeout=6 * 3600)
    except approvals.ApprovalRejected:
        return
    for t in pending:
        if decision.get("approved"):
            db.update("tasks", "id", t["id"], {"status": "CANCELLED", "error": "Started as a new run on " + device_id})
            ctx = (t.get("result") or {}).get("queued_context", "")
            instr = t["instruction"] + (f"\n\n(Conversation this was asked in:\n{ctx})" if ctx else "")
            supervisor.submit(instr, source="queued", session_id=t.get("session_id"), origin_device=t.get("origin_device"),
                              target_device=device_id)
        else:
            db.update("tasks", "id", t["id"], {"status": "CANCELLED", "error": "You declined running it on " + device_id})
        bus.publish("task.status", {"status": "CANCELLED"}, task_id=t["id"])
