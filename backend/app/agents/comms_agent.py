"""Communication Agent (PRD 10): prepare a message, resolve recipients, get explicit approval, then hand off to
WhatsApp/SMS on the phone. It never claims a message was *sent* — only that it was handed off for the user to send."""

from __future__ import annotations

from typing import Literal
from urllib.parse import quote

from pydantic import BaseModel, Field

from .. import memory
from ..llm import llm
from .base import WorkerContext, WorkerError


class Draft(BaseModel):
    recipient_names: list[str] = Field(description="Who the message goes to, as referenced by the user (Latin script)")
    channel: Literal["whatsapp", "sms", "email"] = "whatsapp"
    language: str = Field(description="BCP-47 code of the message language, e.g. te-IN, hi-IN, en-IN")
    message: str = Field(description="The exact message text, natural and concise, in that language")
    attach_files: bool = Field(description="True if the generated document should be attached")


SYSTEM = """You are the Communication Agent. Draft the exact message the user wants to send. Use only facts from the
provided context; never invent figures or commitments. Write in the language the user asked for; if unspecified,
use the user's language ({lang}). Keep WhatsApp messages short and warm; Indian conventions are fine (e.g. 'Hi Raj garu')."""


async def run(ctx: WorkerContext) -> dict:
    ctx.op("Drafting the message")
    digest = ctx.dep_digest(5000)
    draft = await llm.json(SYSTEM.format(lang=ctx.language),
                           f"User request: {ctx.task['instruction']}\nThis step: {ctx.instruction}\n\nContext:\n{digest}",
                           Draft, tier="smart", max_tokens=1500)

    # Recipients: prefer people already resolved by the Memory Agent, else resolve here (asking if ambiguous).
    resolved: dict[str, dict] = {}
    for d in ctx.dep_outputs():
        for p in (d.get("output") or {}).get("people", []):
            resolved[p["name"].lower()] = p
    recipients: list[dict] = []
    for name in draft.recipient_names:
        hit = next((p for k, p in resolved.items() if name.lower() in k or k in name.lower()), None)
        if not hit:
            cands = memory.resolve_person(name)
            if len(cands) == 1:
                c = cands[0]
            elif len(cands) > 1:
                choice = await ctx.ask_choice(f"Send to which {name}?", [
                    {"id": c["id"], "label": c["canonical_name"], "detail": c.get("relationship", "")} for c in cands[:5]])
                c = next((x for x in cands if x["id"] == choice), None)
            else:
                c = None
            if c:
                hit = {"id": c["id"], "name": c["canonical_name"], "phone": (c["identifiers"] or {}).get("phone"),
                       "email": (c["identifiers"] or {}).get("email")}
        if hit:
            recipients.append(hit)
        else:
            recipients.append({"id": None, "name": name, "phone": None, "email": None})

    attachments = []
    if draft.attach_files:
        for d in ctx.dep_outputs():
            for f in (d.get("output") or {}).get("files", []):
                if f.get("kind") == "pptx":
                    attachments.append({"name": f["name"], "url": f["url"]})

    missing = [r["name"] for r in recipients if draft.channel in ("whatsapp", "sms") and not r.get("phone")]
    ctx.op("Waiting for your approval to send")
    decision = await ctx.request_approval(
        action_type=f"message.{draft.channel}", risk="high",
        title=f"Send {draft.channel.title()} to " + ", ".join(r["name"] for r in recipients),
        target=", ".join(f"{r['name']} ({r.get('phone') or r.get('email') or 'no number — you pick'})" for r in recipients),
        payload={"channel": draft.channel, "language": draft.language, "message": draft.message,
                 "recipients": recipients, "attachments": attachments, "missing_numbers": missing})
    if not decision.get("approved"):
        return {"summary": "You declined — nothing was sent.", "status": "declined", "message": draft.message}

    edited = (decision.get("payload") or {}).get("message") or draft.message
    handoffs = []
    for r in recipients:
        phone = "".join(ch for ch in (r.get("phone") or "") if ch.isdigit())
        if draft.channel == "whatsapp":
            link = f"https://wa.me/{phone}?text={quote(edited)}" if phone else f"https://wa.me/?text={quote(edited)}"
        elif draft.channel == "sms":
            link = f"sms:{phone}?body={quote(edited)}"
        else:
            link = f"mailto:{r.get('email') or ''}?body={quote(edited)}"
        handoffs.append({"recipient": r["name"], "phone": phone or None, "link": link})
    if not handoffs:
        raise WorkerError("No recipients to hand off to.")
    ctx.emit("comms.handoff", channel=draft.channel, message=edited, handoffs=handoffs, attachments=attachments)
    label = {"whatsapp": "WhatsApp", "sms": "SMS", "email": "email"}[draft.channel]
    return {"summary": f"Prepared and handed off to {label} for " + ", ".join(h["recipient"] for h in handoffs)
                       + " — you tap send on your phone.",
            "status": "handed_off", "channel": draft.channel, "message": edited, "handoffs": handoffs,
            "attachments": attachments}
