"""Unequal live voice agent (LiveKit Agents worker, self-hosted LiveKit OSS server).

You talk, it talks back in ~1 s, you can interrupt. It acts through Unequal's MCP tools (open on laptop with
browser-use, open on phone, search with Tavily, ask memory, run multi-agent tasks) and narrates background tasks
by itself as they progress.

Run (after the backend is up):   .venv/Scripts/python voice_agent.py dev
"""

from __future__ import annotations

import asyncio
import logging
import os

import httpx
from dotenv import load_dotenv
from livekit.agents import Agent, AgentSession, JobContext, WorkerOptions, cli
from livekit.agents.llm import mcp
from livekit.plugins import openai as lk_openai   # plugins MUST be imported here (main thread), not inside a call
from livekit.plugins import silero

try:
    from livekit.plugins import sarvam
except ImportError:      # optional
    sarvam = None
try:
    from livekit.plugins import aws
except ImportError:      # optional
    aws = None

from app.persona import SPOKEN_STYLE, address_boss

load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))
log = logging.getLogger("unequal.voice")

BACKEND = os.getenv("BACKEND_URL", f"http://127.0.0.1:{os.getenv('PORT', '8080')}").rstrip("/")
TOKEN = os.getenv("APP_TOKEN", "").strip()
HEADERS = {"X-Equal-Token": TOKEN} if TOKEN else {}

INSTRUCTIONS = """You are Unequal, the user's personal AI on a live voice call. The user is Indian and may speak
Telugu, Hindi or English, often mixed. Reply in the language they used, warm and brief: one or two short spoken
sentences, no lists, no markdown, never read out links or tool names.

Act, don't explain. Call tools immediately:
- "open X / play Y / show me Z" on the laptop -> open_on_laptop (say "Opening it." first, it takes a few seconds)
- anything on their phone ("YouTube lo ... pettu", "open WhatsApp") -> open_on_phone for one step, do_on_phone for several
- questions about their own life (bills, rent, people, appointments, calls) -> ask_memory first; if it finds nothing, say
  you don't know yet — never invent personal facts
- "what's due / what do I have today" -> whats_due
- general knowledge or news -> search_web
- bigger jobs (research + documents + email, several steps) -> run_task, then tell them you've started and they'll
  hear updates; don't wait for it
- "do X in the background / find out and tell me" on the web -> browse_in_background, keep talking meanwhile
- "do this on my PC / laptop / phone" -> do_on_device; if that device is offline it gets queued and the user approves
  it when the device is back — tell them that plainly
- the user may move between phone and laptop: it is ONE conversation; use session_recap if they refer to earlier
- if a name could be several people, ask which one
Anything that sends, pays or deletes is confirmed by the user (on screen, or by clearly saying yes — then call
answer_approval). Tell them when their OK is needed.""" + "\n\n" + SPOKEN_STYLE


def _llm():
    if os.getenv("OPENAI_API_KEY"):
        return lk_openai.LLM(model=os.getenv("VOICE_LLM_MODEL", "gpt-4.1-mini"))
    if os.getenv("COMPAT_API_KEY") and os.getenv("COMPAT_BASE_URL"):
        return lk_openai.LLM(model=os.getenv("COMPAT_FAST_MODEL") or os.getenv("COMPAT_SMART_MODEL"),
                             api_key=os.getenv("COMPAT_API_KEY"), base_url=os.getenv("COMPAT_BASE_URL"))
    return aws.LLM(model=os.getenv("VOICE_BEDROCK_MODEL", "anthropic.claude-haiku-5-5"),
                   region=os.getenv("AWS_REGION", "us-east-1"))


def _stt():
    if os.getenv("SARVAM_API_KEY") and sarvam:
        return sarvam.STT(language="unknown", model=os.getenv("VOICE_STT_MODEL", "saarika:v2.5"))
    return lk_openai.STT()


def _tts():
    if os.getenv("SARVAM_API_KEY") and sarvam:
        return sarvam.TTS(target_language_code=os.getenv("VOICE_TTS_LANGUAGE", "en-IN"),
                          model=os.getenv("VOICE_TTS_MODEL", "bulbul:v2"),
                          speaker=os.getenv("VOICE_TTS_SPEAKER", "anushka"))
    return lk_openai.TTS(voice=os.getenv("VOICE_OPENAI_VOICE", "nova"))


class Unequal(Agent):
    def __init__(self, device: str = "") -> None:
        where = {"phone": "The user is talking from their PHONE right now (maybe on the move; the laptop may be closed).",
                 "desktop": "The user is talking from their LAPTOP right now."}.get(device, "")
        super().__init__(
            instructions=INSTRUCTIONS + ("\n\n" + where if where else ""),
            mcp_servers=[mcp.MCPServerHTTP(url=f"{BACKEND}/mcp/sse", headers=HEADERS, timeout=10,
                                           client_session_timeout_seconds=180)],
        )

    async def on_user_turn_completed(self, turn_ctx, new_message) -> None:
        """Before replying, run Unequal's intent layer (rules + names + money/dates, ~3 ms) and hand the result to the
        model as a hint, so it picks the right tool and device first time and asks when a name is ambiguous."""
        text = getattr(new_message, "text_content", None) or ""
        if not text:
            return
        try:
            async with httpx.AsyncClient(timeout=3, headers=HEADERS) as c:
                u = (await c.post(f"{BACKEND}/api/v1/intent", json={"text": text})).json()
            hint = "; ".join(f"“{x['text']}” → {x['intent']} via {x['route']}" + (f" on {x['device']}" if x.get("device") else "")
                             for x in u.get("clauses", []))
            ask = [p for p in u.get("needs_clarification", [])]
            note = f"Intent analysis (hint, verify against what the user said): {hint}."
            if ask:
                note += f" Needs clarification before acting: {ask}."
            turn_ctx.add_message(role="system", content=note)
        except Exception:
            pass

    async def on_enter(self) -> None:
        self.session.say("Ready when you are, boss.", allow_interruptions=True)


async def narrate(session: AgentSession, started_at: float) -> None:
    """Speak background-task progress without being asked: approvals needed, and results when done."""
    said: dict[str, str] = {}
    async with httpx.AsyncClient(timeout=10, headers=HEADERS) as client:
        while True:
            await asyncio.sleep(2.0)
            try:
                tasks = (await client.get(f"{BACKEND}/api/v1/tasks?limit=6")).json()
                pending = (await client.get(f"{BACKEND}/api/v1/approvals?status=pending")).json()
            except Exception:
                continue
            for a in pending:
                key = "apr:" + a["id"]
                if key not in said and a.get("created_at", 0) >= started_at:
                    said[key] = "1"
                    ask = "Quick question on your screen: " if a.get("kind") == "clarification" else "I need your OK on screen: "
                    session.say(address_boss(ask + a.get("title", "")), allow_interruptions=True)
            for t in tasks:
                if t.get("source") != "voice" or t.get("created_at", 0) < started_at:
                    continue
                prev = said.get(t["id"])
                if t["status"] in ("COMPLETED", "FAILED", "CANCELLED") and prev != "done":
                    said[t["id"]] = "done"
                    text = t.get("spoken") or (f"That didn't work: {t.get('error')}" if t.get("error") else "Done.")
                    session.say(address_boss(text), allow_interruptions=True)


async def log_turn(role: str, text: str, device: str) -> None:
    """Every spoken turn goes into the shared session (phone + laptop are one conversation)."""
    try:
        async with httpx.AsyncClient(timeout=5, headers=HEADERS) as c:
            await c.post(f"{BACKEND}/api/v1/session/turn", json={"role": role, "text": text, "device": device, "meta": {"surface": "voice"}})
    except Exception:
        pass


async def call_state(state: str) -> None:
    """Tell the backend a call started/ended: while live it does no embedding work; after, it consolidates."""
    try:
        async with httpx.AsyncClient(timeout=5, headers=HEADERS) as c:
            await c.post(f"{BACKEND}/api/v1/call/{state}")
    except Exception:
        pass


async def call_heartbeat() -> None:
    while True:
        await asyncio.sleep(300)
        await call_state("start")


async def entrypoint(ctx: JobContext) -> None:
    await ctx.connect()
    participant = await ctx.wait_for_participant()
    await call_state("start")
    beat = asyncio.create_task(call_heartbeat())

    async def _ended() -> None:
        beat.cancel()
        await call_state("end")
    ctx.add_shutdown_callback(_ended)
    device = (participant.attributes or {}).get("device", "")
    session = AgentSession(
        stt=_stt(), llm=_llm(), tts=_tts(),
        vad=silero.VAD.load(),                 # VAD: knows when you start and stop speaking
        allow_interruptions=True,              # barge-in: talk over the agent and it stops
        min_interruption_duration=0.35,        # ignore coughs/clicks shorter than this
        min_endpointing_delay=0.35,            # how long a pause ends your turn (lower = snappier)
        max_endpointing_delay=3.0,
        resume_false_interruption=True,        # if it was just noise, carry on speaking
    )

    @session.on("conversation_item_added")
    def _on_item(ev) -> None:
        item = ev.item
        text = getattr(item, "text_content", None) or ""
        role = getattr(item, "role", "")
        if text and role in ("user", "assistant"):
            asyncio.create_task(log_turn(role, text, device if role == "user" else ""))

    await session.start(room=ctx.room, agent=Unequal(device))
    import time
    task = asyncio.create_task(narrate(session, time.time()))
    ctx.add_shutdown_callback(lambda: task.cancel())


if __name__ == "__main__":
    os.environ.setdefault("LIVEKIT_URL", "ws://127.0.0.1:7880")
    os.environ.setdefault("LIVEKIT_API_KEY", "devkey")
    os.environ.setdefault("LIVEKIT_API_SECRET", "secret")
    cli.run_app(WorkerOptions(entrypoint_fnc=entrypoint))
