"""Equal Companion backend — FastAPI app (PRD 12.3 API contracts + voice, context ingestion and live streams)."""

from __future__ import annotations

import json
import os
import re
import asyncio
import logging
from time import perf_counter
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, Response
from pydantic import BaseModel, Field

from . import approvals, browser_runtime, browser_use_runner, context_ingest, db, line, memory, seed, voice
from .config import REPO_DIR, settings
from .events import bus, task_events
from .llm import llm
from .supervisor import supervisor

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("equal")
STATIC = Path(__file__).resolve().parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.app_env == "production" and (len(settings.app_token) < 24 or settings.app_token.startswith("replace-with-")):
        raise RuntimeError("A random APP_TOKEN of at least 24 characters is required in production")
    supervisor.start()
    db.conn()
    if settings.seed_demo and seed.seed():
        log.info("Seeded demo personal context (SEED_DEMO=1)")
    # Work that was running when the last process died: resume what is safe to repeat, honestly close the rest.
    from . import recover
    staging = os.getenv("STAGING_MODE") == "1"
    if not staging:
        recover.interrupted(supervisor.submit)
    db.execute("UPDATE agent_runs SET status = 'CANCELLED' WHERE status NOT IN ('COMPLETED','FAILED','CANCELLED','SKIPPED')")
    db.execute("UPDATE approvals SET status = 'expired' WHERE status = 'pending'")
    # pre-warm the name/number understanding and FTS index so the first voice query is instant
    try:
        memory.search("warm up bill rent", 1)
    except Exception:
        log.exception("memory warm-up failed")
    from . import consolidate, embeddings
    embeddings.load_async()     # multilingual vectors load in the background; recall is BM25 until ready
    consolidate.init()
    log.info("LLM providers active: %s | browser: %s | voice: %s", llm.active() or "NONE", settings.browser_mode,
             settings.voice_provider if voice.configured() else "device-only")
    from . import mem0_bridge
    from . import agent
    from . import maintenance as db_maintenance
    from . import schedules
    schedules.init()
    maintenance = [] if staging else [asyncio.create_task(consolidate.scheduler()),   # consolidates quiet conversations
                   asyncio.create_task(db_maintenance.loop())]     # keeps the database tidy (retention rules)
    if not staging:
        maintenance.append(asyncio.create_task(schedules.loop(_scheduled_run)))     # reminders and timed tasks
    if agent.available():
        maintenance.append(asyncio.create_task(agent.warmup()))     # first request must not pay the cold-start cost
    if mem0_bridge.configured():
        maintenance.append(asyncio.create_task(mem0_bridge.sync()))
    if settings.app_env == "production" and settings.browser_headless:
        maintenance.append(asyncio.create_task(browser_use_runner.warmup()))
    try:
        yield
    finally:
        for task in maintenance:
            task.cancel()
        await asyncio.gather(*maintenance, return_exceptions=True)
        await supervisor.shutdown()
        await voice.close()
        await browser_use_runner.shutdown()
        await browser_runtime.shutdown()


app = FastAPI(title="Unequal AI", version="1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

try:  # MCP tools (FastMCP) in-process, so they share memory, the supervisor and the phone bridge
    from .mcp_tools import mcp as _mcp
    app.mount("/mcp", _mcp.sse_app())
except Exception as _e:  # backend still works without MCP
    logging.getLogger("equal").warning("MCP tools not mounted: %s", _e)


@app.middleware("http")
async def require_mcp_token(request: Request, call_next):
    if request.url.path == "/mcp" or request.url.path.startswith("/mcp/"):
        if settings.app_token and request.headers.get("x-equal-token") != settings.app_token:
            return Response(status_code=401)
        from . import devices
        with devices.request_device(request.headers.get("x-equal-device", "")):
            return await call_next(request)
    return await call_next(request)


def auth(request: Request) -> None:
    if not settings.app_token:
        return
    token = request.headers.get("x-equal-token") or request.query_params.get("token")
    if token != settings.app_token:
        raise HTTPException(401, "invalid or missing device token")
    from . import clients
    clients.touch(request)                      # remember which device used the token (see the You page)


API = "/api/v1"


# ---- health / config ------------------------------------------------------------
@app.get("/health")
def health():
    return {"ok": True, "llm": llm.active(), "browser_mode": settings.browser_mode,
            "voice": voice.configured(), "telephony": settings.telephony_enabled}


@app.get(f"{API}/config", dependencies=[Depends(auth)])
def config():
    return {"llm_providers": llm.active(), "browser_mode": settings.browser_mode, "voice_stt": voice.configured(),
            "voice_tts": voice.configured(), "voice_live": settings.voice_live_enabled,
            "voice_provider": settings.voice_provider, "telephony": settings.telephony_enabled,
            "profile": db.get_profile()}


def line_local(request: Request) -> bool:
    loopback = {"localhost", "127.0.0.1", "::1"}
    return bool(request.client and request.client.host in loopback and request.url.hostname in loopback)


def line_remote() -> bool:
    return settings.line_remote_enabled and bool(settings.app_token)


class LineVisibility(BaseModel):
    visible: bool


@app.get(f"{API}/line", dependencies=[Depends(auth)])
def line_state(request: Request):
    from . import embeddings
    available = (line_local(request) and line.available()) or line_remote()
    # `visible` is the user's choice (what the switch shows); `running` says whether the bar process is checking in.
    # Reporting running-and-visible here made the switch flip to "Web app" during a restart while the bar stayed up.
    return {"available": available, "visible": available and line.visible(), "running": line.running(),
            "locked": embeddings.live()}          # a voice call is in progress: don't move it between surfaces


@app.post(f"{API}/line/heartbeat", dependencies=[Depends(auth)])
async def line_heartbeat(request: Request):
    if not (line_local(request) or line_remote()):
        raise HTTPException(403, "The Line runs on this computer.")
    return {"visible": line.heartbeat(), "commands": line.take_commands()}


@app.put(f"{API}/line", dependencies=[Depends(auth)])
async def line_visibility(request: Request, body: LineVisibility):
    origin = request.headers.get("origin")
    local = line_local(request) and line.available()
    allowed_origins = {str(request.base_url).rstrip("/"), settings.public_base_url.rstrip("/")} - {""}
    if not (local or line_remote()) or (origin and origin not in allowed_origins):
        raise HTTPException(403, "The Line must be controlled from your Unequal app.")
    if body.visible and not local and not line.running():
        raise HTTPException(409, "Start The Line on your Windows desktop and connect it to this server.")
    from . import embeddings
    if embeddings.live():
        raise HTTPException(409, "A call is in progress. Finish it before switching.")
    try:
        line.set_visible(body.visible, launch_local=local)
    except OSError as exc:
        raise HTTPException(503, "The Line couldn't start.") from exc
    bus.publish("line.visibility", {"visible": body.visible}, actor="desktop")
    return {"available": True, "visible": body.visible}


# ---- tasks -----------------------------------------------------------------------
class TaskIn(BaseModel):
    instruction: str = Field(min_length=1, max_length=4000)
    source: str = "text"            # text | voice | share
    language: str | None = None     # from STT, if known
    attachments: list[dict] = []    # [{"kind": "text"|"url", "text": "..."}] — treated as data


def task_detail(task_id: str) -> dict:
    task = db.get("tasks", "id", task_id)
    if not task:
        raise HTTPException(404, "task not found")
    task["agents"] = db.query("SELECT * FROM agent_runs WHERE task_id = ? ORDER BY created_at", [task_id])
    task["approvals"] = db.query("SELECT * FROM approvals WHERE task_id = ? ORDER BY created_at", [task_id])
    from .agents.base import artifact_url
    task["artifacts"] = [dict(a, url=artifact_url(a)) for a in
                         db.query("SELECT * FROM artifacts WHERE task_id = ? ORDER BY created_at", [task_id])]
    return task


@app.post(f"{API}/tasks", dependencies=[Depends(auth)], status_code=201)
async def create_task(body: TaskIn, request: Request):
    device = request.headers.get("x-equal-device") or ("phone" if "native=1" in (request.headers.get("referer") or "") else "")
    surface = request.headers.get("x-equal-surface") or ("phone" if device == "phone" else "web")
    started = perf_counter()
    task = await _run_task(body, device, surface)
    bus.publish("turn.timing", {"surface": surface, "status": task["status"],
                                "ms": round((perf_counter() - started) * 1000)},
                task_id=task["id"], session_id=task["session_id"], actor="api")
    return task


async def _run_task(body: TaskIn, device: str, surface: str):
    from . import devices, sessions
    device = device or "desktop"
    language = body.language
    if body.source == "voice" and (not language or language in {"auto", "unknown"}):
        language = voice.transcript_language(body.instruction)
    if device:
        devices.set_active(device)
        devices.seen(device)
    # The LiveKit worker records its spoken conversation, including replies sent through this endpoint.
    if surface == "live-call":
        session_id = sessions.current_id()
    else:
        user_turn = sessions.add_turn("user", body.instruction, device, {"surface": surface, "source": body.source})
        session_id = user_turn["session_id"]
    if body.attachments:   # shared content always goes through the planner
        return supervisor.submit(body.instruction, source=body.source, language=language,
                                 attachments=body.attachments, origin_device=device or None,
                                 session_id=session_id, record_reply=True)
    from . import router
    out = await router.handle(body.instruction, device=device, source=body.source, language=language,
                              session_id=session_id, desktop_links_on_client=device == "desktop" and surface == "line")
    links = {"desktop_urls": out["desktop_urls"]} if out["desktop_urls"] else {}
    if out["plan_task"]:
        return {**out["plan_task"], **links}
    reply = out["reply"]
    reply = await voice.keep_language(reply, body.instruction)       # never answer in a language the user does not speak
    if body.source == "voice" and (out.get("agent") is None or language == "en-IN"):
        reply = await voice.localize_reply(reply, body.instruction, language)
    task = router.record_quick_task(body.instruction, reply, out["understood"], device,
                                    session_id=session_id, language=language)
    if surface != "live-call":
        sessions.add_turn("assistant", reply, device, {"task_id": task["id"], "surface": surface}, session_id=session_id)
    return {**task, **links}


class IntentIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    device: str = ""
    fast: bool = False          # rules only (no model call): used as a hint on the live-voice hot path


@app.post(f"{API}/intent", dependencies=[Depends(auth)])
async def detect_intent(body: IntentIn):
    """Intent layer only (no action): clauses, intents, routes, device, slots, people, money/dates."""
    from . import devices, intent
    return await intent.understand(body.text, body.device or devices.active(), use_llm=not body.fast)


@app.get(f"{API}/tasks", dependencies=[Depends(auth)])
def list_tasks(limit: int = 30, current_session: bool = False):
    conditions, args = "", []
    if current_session:
        from . import sessions
        session = sessions.current(create=False)
        if not session or db.now() - session["last_active"] >= sessions.IDLE_ROLLOVER_S:
            return []
        conditions = "WHERE session_id = ? AND source != 'system' "
        args = [session["id"]]
    return db.query("SELECT id, instruction, language, source, origin_device, status, error, created_at, updated_at, "
                    f"json_extract(result, '$.spoken') AS spoken FROM tasks {conditions}ORDER BY created_at DESC LIMIT ?",
                    [*args, limit])


@app.get(f"{API}/tasks/{{task_id}}", dependencies=[Depends(auth)])
def get_task(task_id: str):
    return task_detail(task_id)


@app.post(f"{API}/tasks/{{task_id}}/cancel", dependencies=[Depends(auth)])
def cancel_task(task_id: str):
    if not db.get("tasks", "id", task_id):
        raise HTTPException(404, "task not found")
    return {"cancelled": supervisor.cancel(task_id)}


@app.get(f"{API}/tasks/{{task_id}}/events", dependencies=[Depends(auth)])
def get_events(task_id: str, after: int = 0):
    return task_events(task_id, after)


# ---- agents ---------------------------------------------------------------------
@app.get(f"{API}/agents", dependencies=[Depends(auth)])
def list_agents(active: bool = True):
    if active:
        return db.query("SELECT * FROM agent_runs WHERE status IN ('QUEUED','RUNNING','WAITING') ORDER BY created_at")
    return db.query("SELECT * FROM agent_runs ORDER BY created_at DESC LIMIT 100")


@app.get(f"{API}/agents/{{agent_id}}", dependencies=[Depends(auth)])
def get_agent(agent_id: str):
    run = db.get("agent_runs", "id", agent_id)
    if not run:
        raise HTTPException(404, "agent not found")
    run["events"] = db.query("SELECT * FROM events WHERE agent_id = ? ORDER BY seq", [agent_id])
    return run


# ---- approvals --------------------------------------------------------------------
class DecisionIn(BaseModel):
    approved: bool
    choice: str | None = None       # for clarifications
    payload: dict | None = None     # user-edited payload (e.g. message text)
    note: str | None = None


@app.get(f"{API}/approvals", dependencies=[Depends(auth)])
def list_approvals(status: str = "pending"):
    return db.query("SELECT * FROM approvals WHERE status = ? ORDER BY created_at DESC", [status])


@app.post(f"{API}/approvals/{{approval_id}}/decision", dependencies=[Depends(auth)])
def decide(approval_id: str, body: DecisionIn):
    try:
        return approvals.decide(approval_id, body.approved, body.choice, body.payload, body.note)
    except KeyError:
        raise HTTPException(404, "approval not found")
    except ValueError as e:
        raise HTTPException(409, str(e))


# ---- memory ----------------------------------------------------------------------
class MemoryIn(BaseModel):
    content: str = Field(min_length=1, max_length=2000)
    category: str = "semantic"
    entity_id: str | None = None


class MemoryEdit(BaseModel):
    content: str = Field(min_length=1, max_length=2000)


class EntityIn(BaseModel):
    type: str = "person"
    canonical_name: str
    aliases: list[str] = []
    identifiers: dict = {}
    relationship: str = ""
    notes: str = ""


@app.get(f"{API}/memory/search", dependencies=[Depends(auth)])
def memory_search(q: str, limit: int = 10):
    results, ms = memory.search(q, limit, include_sensitive=True, with_timing=True)
    return {"results": results, "recall_ms": ms}


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    language: str = "en-IN"


@app.post(f"{API}/memory/ask", dependencies=[Depends(auth)])
async def memory_ask(body: AskIn):
    from . import memory_ask as ma
    return await ma.ask(body.question, body.language)


@app.get(f"{API}/memory/attention", dependencies=[Depends(auth)])
def memory_attention(days: int = 7):
    return memory.attention(days)


@app.get(f"{API}/memory/timeline", dependencies=[Depends(auth)])
def memory_timeline(limit: int = 100, skip_calendar: bool = False):
    """Newest first. skip_calendar=true leaves out the calendar events (hundreds of future entries would otherwise fill the list)."""
    rows = memory.timeline(max(limit, 1000) if skip_calendar else limit)
    if skip_calendar:
        rows = [r for r in rows if r.get("category") != "calendar"][:limit]
    return rows


@app.get(f"{API}/memory/{{memory_id}}/history", dependencies=[Depends(auth)])
def memory_history(memory_id: str):
    return memory.history(memory_id)


class UnderstandIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


@app.post(f"{API}/understand", dependencies=[Depends(auth)])
def understand(body: UnderstandIn):
    """The India understanding layer as an API: names -> contacts, money/dates normalised, ambiguity flagged."""
    from . import indic_itn, names as nm
    corrected, hits = nm.find_names(body.text)
    itn = indic_itn.annotate(corrected)
    people = [{"span": h.span, "candidates": h.names, "entity_ids": h.entity_ids, "ambiguous": h.ambiguous,
               "corrected_to": h.replacement} for h in hits]
    return {"text": body.text, "corrected": corrected, "people": people, "entities": itn["entities"],
            "needs_clarification": [p for p in people if p["ambiguous"]] + itn["needs_clarification"]}


@app.get(f"{API}/memory", dependencies=[Depends(auth)])
def memory_list(status: str = "active", category: str | None = None):
    return {"profile": db.get_profile(), "memories": memory.list_memories(status, category),
            "proposals": memory.list_memories("proposed"), "entities": memory.list_entities()}


@app.post(f"{API}/memory", dependencies=[Depends(auth)], status_code=201)
def memory_add(body: MemoryIn):
    m = memory.add_memory(body.content, category=body.category, entity_id=body.entity_id, source="user")
    bus.publish("memory.added", m, actor="user")
    return m


@app.post(f"{API}/memory/proposals", dependencies=[Depends(auth)], status_code=201)
def memory_propose(body: MemoryIn):
    m = memory.propose_memory(body.content, source="user", category=body.category, entity_id=body.entity_id)
    bus.publish("memory.proposed", m, actor="user")
    return m


@app.post(f"{API}/memory/{{memory_id}}/confirm", dependencies=[Depends(auth)])
def memory_confirm(memory_id: str):
    m = memory.set_memory_status(memory_id, "active")
    if not m:
        raise HTTPException(404, "memory not found")
    for old in (m.get("meta") or {}).get("conflicts_with", []):  # user confirmed the newer fact
        memory.set_memory_status(old, "rejected")
    bus.publish("memory.confirmed", {"id": memory_id}, actor="user")
    return m


@app.post(f"{API}/memory/{{memory_id}}/reject", dependencies=[Depends(auth)])
def memory_reject(memory_id: str):
    m = memory.set_memory_status(memory_id, "rejected")
    if not m:
        raise HTTPException(404, "memory not found")
    return m


@app.put(f"{API}/memory/{{memory_id}}", dependencies=[Depends(auth)])
def memory_edit(memory_id: str, body: MemoryEdit):
    m = memory.edit_memory(memory_id, body.content)
    if not m:
        raise HTTPException(404, "memory not found")
    return m


@app.delete(f"{API}/memory/{{memory_id}}", dependencies=[Depends(auth)])
def memory_delete(memory_id: str):
    return {"deleted": db.delete("memories", "id", memory_id)}


@app.get(f"{API}/entities", dependencies=[Depends(auth)])
def entities(type: str | None = None):
    return memory.list_entities(type)


@app.post(f"{API}/entities", dependencies=[Depends(auth)], status_code=201)
def entity_add(body: EntityIn):
    return memory.upsert_entity(source="user", **body.model_dump())


@app.delete(f"{API}/entities/{{entity_id}}", dependencies=[Depends(auth)])
def entity_delete(entity_id: str):
    return {"deleted": db.delete("entities", "id", entity_id)}


# ---- personal context ingestion (from the phone) ----------------------------------
class IngestIn(BaseModel):
    contacts: list[dict] = []
    sms: list[dict] = []
    calls: list[dict] = []
    notifications: list[dict] = []
    calendar: list[dict] = []


class ShareIn(BaseModel):
    text: str = ""
    image_b64: str | None = None
    mime: str | None = None
    run_task: bool = False          # also start a task about the shared content
    instruction: str | None = None


@app.post(f"{API}/context/ingest", dependencies=[Depends(auth)])
async def ingest(body: IngestIn):
    out = {"contacts": context_ingest.ingest_contacts(body.contacts),
           "calls": (context_ingest.ingest_calls(body.calls) if settings.context_sync_calls
                     else ({"skipped": "call log sync is off"} if body.calls else 0)),
           "notifications": context_ingest.ingest_notifications(body.notifications),
           "calendar": context_ingest.ingest_calendar(body.calendar),
           "sms": (await context_ingest.ingest_sms(body.sms) if settings.context_sync_sms
                   else {"received": len(body.sms or []), "skipped": "SMS sync is off"})}
    bus.publish("context.ingested", out, actor="phone")
    return out


@app.post(f"{API}/context/share", dependencies=[Depends(auth)])
async def share(body: ShareIn):
    out = await context_ingest.ingest_share(body.model_dump())
    if body.run_task:
        text = "\n".join(out.get("facts") or [body.text])
        task = supervisor.submit(body.instruction or "Look at what I just shared and help me act on it.", source="share",
                                 attachments=[{"kind": "share", "text": text}])
        out["task_id"] = task["id"]
    return out


# ---- voice ------------------------------------------------------------------------
class SpeakIn(BaseModel):
    text: str = Field(min_length=1, max_length=2500)
    language: str | None = None


@app.post(f"{API}/voice/transcribe", dependencies=[Depends(auth)])
async def transcribe(request: Request, audio: UploadFile = File(...), language: str | None = Form(None),
                     keyterms: bool | None = Form(None)):
    if request.headers.get("x-equal-surface") == "web" and request.headers.get("x-equal-mic") != "2":
        # An old web page left open (it predates the wake word, the auto-off and the bar taking over the mic): its open
        # microphone must not keep sending audio. Refuse it, with a message that says why.
        raise HTTPException(409, "This page is out of date and its microphone is being ignored. Reload it (Ctrl+Shift+R).")
    data = await audio.read()
    if not data:
        raise HTTPException(400, "empty audio")
    # An old web page (open for hours in a browser tab) keeps its microphone running with none of the newer safety rules
    # (wake phrase, auto-off, stop when the bar owns the mic). Refuse its audio so nothing is transcribed or saved.
    if request.headers.get("x-equal-surface") == "web" and request.headers.get("x-equal-mic") != "2":
        raise HTTPException(409, "This page is out of date and its microphone is off. Reload it (Ctrl+Shift+R).")
    from . import sessions
    session_id = sessions.current_id()
    started = perf_counter()
    trace = {"stage": "Transcription", "provider": settings.voice_provider,
             "surface": request.headers.get("x-equal-surface", ""), "ok": False}
    try:
        timeout = 10 if request.headers.get("x-equal-surface") == "line" else 45
        if keyterms is None:
            keyterms = True            # hints (contacts + the assistant's own vocabulary) on every surface
        result = await voice.transcribe(data, audio.filename or "audio.wav", audio.content_type or "audio/wav",
                                        language, use_keyterms=keyterms, timeout=timeout)
        trace.update(model=result.get("model"), language=result.get("language_code"), ok=True)
        return result
    except voice.VoiceUnavailable as e:
        raise HTTPException(503, str(e))
    finally:
        bus.publish("voice.timing", {**trace, "ms": round((perf_counter() - started) * 1000)},
                    actor="voice", session_id=session_id)


@app.post(f"{API}/voice/speak", dependencies=[Depends(auth)])
async def speak(body: SpeakIn, request: Request):
    started = perf_counter()
    ok = False
    try:
        timeout = 30
        wav = await voice.speak(body.text, body.language, timeout=timeout)
        ok = True
    except voice.VoiceUnavailable as e:
        raise HTTPException(503, str(e))
    finally:
        model = settings.sarvam_tts_model if settings.voice_provider == "sarvam" else settings.openai_tts_model
        bus.publish("voice.timing", {"stage": "Speech synthesis", "provider": settings.voice_provider,
                                    "surface": request.headers.get("x-equal-surface", ""),
                                    "model": model, "language": body.language, "ok": ok,
                                    "ms": round((perf_counter() - started) * 1000)}, actor="voice")
    return Response(wav, media_type="audio/wav")


@app.get(f"{API}/voice/token", dependencies=[Depends(auth)])
def voice_token(request: Request, device: str = "desktop"):
    """A fresh LiveKit room + token per call; the voice agent worker joins new rooms automatically. The caller's
    device (phone / desktop) travels as a participant attribute so the agent knows where the user is."""
    if not settings.voice_live_enabled:
        raise HTTPException(503, "Live calls are disabled. Use push-to-talk.")
    from livekit import api as lk_api
    from . import devices
    devices.hello(device, {"name": device})
    devices.set_active(device)
    room = f"unequal-{db.new_id('call')}"
    token = (lk_api.AccessToken(settings.livekit_api_key, settings.livekit_api_secret)
             .with_identity(db.new_id("user")).with_name("You").with_attributes({"device": device})
             .with_grants(lk_api.VideoGrants(room_join=True, room=room)).to_jwt())
    url = settings.livekit_public_url
    if not url:  # same host the page came from, LiveKit port
        host = request.url.hostname or "127.0.0.1"
        url = f"ws://{host}:7880" if host not in ("localhost", "127.0.0.1") else settings.livekit_url
    return {"url": url, "token": token, "room": room}


# ---- live stream ----------------------------------------------------------------------
@app.websocket(f"{API}/stream")
async def stream(ws: WebSocket, token: str | None = Query(None), task_id: str | None = Query(None),
                 after: int = Query(0)):
    if settings.app_token and token != settings.app_token:
        await ws.close(code=4401)
        return
    await ws.accept()
    channel = task_id or "*"
    q = bus.subscribe(channel)
    try:
        if task_id:  # replay history so a reconnecting phone catches up
            for e in task_events(task_id, after):
                await ws.send_json(e)
        while True:
            try:
                event = await asyncio.wait_for(q.get(), timeout=20)
                await ws.send_json(event)
            except asyncio.TimeoutError:
                await ws.send_json({"type": "ping", "ts": db.now()})
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        bus.unsubscribe(q, channel)


@app.websocket(f"{API}/tasks/{{task_id}}/stream")
async def task_stream(ws: WebSocket, task_id: str, token: str | None = Query(None), after: int = Query(0)):
    await stream(ws, token=token, task_id=task_id, after=after)


# ---- the user's phone (accessibility "hands") -----------------------------------------
class PhoneHello(BaseModel):
    model: str = ""
    android: str = ""
    hands: bool = False
    screen_on: bool = True


class PhoneResult(BaseModel):
    cmd_id: str
    ok: bool
    data: dict | None = None
    error: str | None = None


@app.post(f"{API}/phone/hello", dependencies=[Depends(auth)])
async def phone_hello(body: PhoneHello):
    from . import devices, phone
    devices.hello("phone", body.model_dump())
    return phone.hello(body.model_dump())


# ---- devices, shared session, trace ---------------------------------------------------------------
class DeviceHello(BaseModel):
    device: str = "desktop"
    name: str = ""
    active: bool = False            # the user is interacting with this device right now


class TurnIn(BaseModel):
    role: str
    text: str
    device: str = ""
    meta: dict = {}


@app.post(f"{API}/devices/hello", dependencies=[Depends(auth)])
def device_hello(body: DeviceHello):
    from . import devices
    st = devices.hello(body.device, {"name": body.name or body.device})
    if body.active:
        devices.set_active(body.device)
    return st


# ---- knowledge: commitments, user model, relations, context preview --------------------------------------------
class CommitmentIn(BaseModel):
    title: str
    detail: str = ""
    device: str | None = None
    importance: int = 3
    effort: int = 2
    person: str | None = None
    due_at: float | None = None


@app.get(f"{API}/knowledge/pending", dependencies=[Depends(auth)])
def knowledge_pending(device: str | None = None):
    """Open commitments ranked by the user's own priorities, with the reasons for each rank."""
    from . import knowledge
    return {"pending": knowledge.prioritized(device), "weights": knowledge.WEIGHTS}


@app.post(f"{API}/knowledge/pending", dependencies=[Depends(auth)], status_code=201)
def knowledge_add(body: CommitmentIn):
    from . import knowledge
    return knowledge.add_commitment(body.title, detail=body.detail, device=body.device, importance=body.importance,
                                    effort=body.effort, person=body.person, due_at=body.due_at, source="user")


@app.patch(f"{API}/knowledge/pending/{{cid}}", dependencies=[Depends(auth)])
def knowledge_edit(cid: str, body: dict):
    from . import knowledge
    allowed = {k: v for k, v in body.items() if k in ("title", "detail", "importance", "effort", "device", "status", "due_at")}
    knowledge.set_commitment(cid, **allowed)
    return db.get("commitments", "id", cid)


@app.post(f"{API}/knowledge/run-pending", dependencies=[Depends(auth)])
async def knowledge_run(device: str = "desktop"):
    from . import router
    return {"reply": router.run_pending(device)}


@app.get(f"{API}/profile", dependencies=[Depends(auth)])
def profile_get():
    from . import profile
    return profile.get()


@app.put(f"{API}/profile", dependencies=[Depends(auth)])
def profile_put(body: dict):
    """Save who the user is (name, what to call them, city, work, about). The agent sees it on every request and memory holds it."""
    from . import profile
    return profile.save(body or {})


@app.get(f"{API}/knowledge/user-model", dependencies=[Depends(auth)])
def user_model_get():
    from . import knowledge
    return {"model": knowledge.user_model(), "prompt": knowledge.user_model_prompt()}


@app.patch(f"{API}/knowledge/user-model", dependencies=[Depends(auth)])
def user_model_patch(body: dict):
    from . import knowledge
    return {"model": knowledge.update_user_model(body, source="user")}


@app.get(f"{API}/knowledge/relations", dependencies=[Depends(auth)])
def relations_list(entity: str | None = None, limit: int = 100):
    from . import knowledge
    knowledge.init()
    rows = knowledge.neighbors(entity, 2, limit) if entity else db.query(
        "SELECT * FROM relations WHERE invalid_at IS NULL ORDER BY created_at DESC LIMIT ?", [limit])
    return {"relations": rows, "readable": knowledge.describe(rows)}


@app.get(f"{API}/context/preview", dependencies=[Depends(auth)])
def context_preview(q: str, device: str = ""):
    """Exactly what the planner would see for this request (no LLM call) — for debugging context engineering."""
    from . import context, sessions
    layers = context.build({"id": "", "instruction": q, "origin_device": device or None,
                            "session_id": sessions.current_id()}, publish=False)
    return {"layers": layers, "chars": {k: len(v) for k, v in layers.items()}, "rendered": context.render(layers)}


@app.get(f"{API}/knowledge/export.md", dependencies=[Depends(auth)])
def knowledge_export():
    """Everything Unequal knows about you, as one readable Markdown file (yours to keep or edit)."""
    from fastapi.responses import PlainTextResponse

    from . import knowledge
    knowledge.init()
    m = knowledge.user_model()
    out = ["# What Unequal knows about you", "", "## You", "", "```json", json.dumps(m, ensure_ascii=False, indent=1), "```", ""]
    out += ["## Pending, most important first", ""] + [f"- {x['title']} — {', '.join(x['why']) or 'normal'}"
                                                     for x in knowledge.prioritized(None)] + [""]
    rel = db.query("SELECT * FROM relations WHERE invalid_at IS NULL ORDER BY created_at")
    out += ["## Connections", ""] + [f"- {s}" for s in knowledge.describe(rel)] + [""]
    mems = db.query("SELECT category, content FROM memories WHERE status = 'active' AND invalid_at IS NULL "
                    "AND sensitive = 0 ORDER BY category, created_at")
    out += ["## Facts", ""] + [f"- [{r['category']}] {r['content']}" for r in mems]
    return PlainTextResponse("\n".join(out), media_type="text/markdown; charset=utf-8")


@app.post(f"{API}/call/start", dependencies=[Depends(auth)])
def call_start():
    """A live voice call began (also sent as a heartbeat). Embedding/indexing is paused until it ends."""
    from . import embeddings
    embeddings.set_live(True)
    return {"live": True}


@app.post(f"{API}/call/end", dependencies=[Depends(auth)])
def call_end():
    """The call is over: resume vector work and consolidate the conversation (facts, commitments, summary, then act)."""
    from . import consolidate, embeddings
    embeddings.set_live(False)
    consolidate.end_session()
    return {"live": False, "consolidating": True}


@app.post(f"{API}/session/consolidate", dependencies=[Depends(auth)])
async def session_consolidate(session_id: str | None = None, force: bool = False):
    from . import consolidate, sessions
    sid = session_id or (sessions.current(create=False) or {}).get("id")
    return await consolidate.consolidate(sid, force=force) if sid else {"skipped": "no session"}


@app.get(f"{API}/session/search", dependencies=[Depends(auth)])
def session_search(q: str, k: int = 5):
    """Search what was actually said across conversations, by meaning (available once calls have been consolidated)."""
    from . import consolidate
    return {"turns": consolidate.recall_turns(q, k)}


@app.get(f"{API}/devices", dependencies=[Depends(auth)])
def device_list():
    from . import devices
    return {"devices": devices.status(), "active": devices.active(),
            "queued": {d: len(devices.pending_for(d)) for d in ("phone", "desktop")}}


@app.post(f"{API}/session/turn", dependencies=[Depends(auth)])
def session_turn(body: TurnIn):
    from . import devices, sessions
    if body.device and body.role == "user":
        devices.set_active(body.device)
    return sessions.add_turn(body.role, body.text, body.device, body.meta)


# ---- AG-UI: the open agent-UI protocol (CopilotKit reads this) -------------------------------------------------
class AguiIn(BaseModel):
    model_config = {"extra": "allow"}
    threadId: str = ""
    runId: str = ""
    messages: list[dict] = []
    state: dict = {}


def _agui_text(messages: list[dict]) -> str:
    for m in reversed(messages):
        if m.get("role") == "user":
            c = m.get("content")
            if isinstance(c, list):
                c = " ".join(p.get("text", "") for p in c if isinstance(p, dict))
            return (c or "").strip()
    return ""


def _agui_snapshot(task_id: str) -> dict:
    t = task_detail(task_id)
    return {"task": {"id": t["id"], "instruction": t["instruction"], "status": t["status"]},
            "agents": [{"id": a["id"], "role": a["role"], "title": a["title"], "status": a["status"],
                        "operation": a.get("current_operation") or "", "summary": ((a.get("output") or {}).get("summary")
                                                                                   if isinstance(a.get("output"), dict) else "") or "",
                        "error": a.get("error") or ""} for a in t["agents"]],
            "approvals": [{"id": a["id"], "kind": a["kind"], "title": a["title"], "target": a.get("target") or "",
                           "risk": a.get("risk") or "", "payload": a.get("payload") or {}, "options": a.get("options") or []}
                          for a in t["approvals"] if a["status"] == "pending"],
            "artifacts": [{"name": a.get("name") or a.get("title") or "file", "url": a["url"]} for a in t["artifacts"]]}


@app.post(f"{API}/agui", dependencies=[Depends(auth)])
async def agui(body: AguiIn, request: Request):
    """Run one Unequal turn and stream it as AG-UI events: RUN_STARTED, STATE_SNAPSHOT (agents + approvals, updated
    live), the reply as a text message, RUN_FINISHED. Same router/supervisor/approval gates as every other surface."""
    from fastapi.responses import StreamingResponse
    terminal = {"COMPLETED", "FAILED", "CANCELLED"}

    def ev(d: dict) -> str:
        return "data: " + json.dumps(d, ensure_ascii=False) + "\n\n"

    async def gen():
        tid_, rid = body.threadId or "thread", body.runId or db.new_id("run")
        yield ev({"type": "RUN_STARTED", "threadId": tid_, "runId": rid})
        text = _agui_text(body.messages)
        if not text:
            yield ev({"type": "RUN_FINISHED", "threadId": tid_, "runId": rid})
            return
        try:
            st = body.state or {}
            device = st.get("device") or request.headers.get("x-equal-device") or ""
            surface = st.get("surface") or request.headers.get("x-equal-surface") or ("phone" if device == "phone" else "web")
            task = await _run_task(TaskIn(instruction=text[:4000], source="text"), device, surface)
            task_id = task["id"]
            last = None
            for _ in range(1800):                               # up to ~12 min (approvals can wait)
                snap = _agui_snapshot(task_id)
                if snap != last:
                    yield ev({"type": "STATE_SNAPSHOT", "snapshot": snap})
                    last = snap
                if snap["task"]["status"] in terminal and not snap["approvals"]:
                    break
                await asyncio.sleep(0.4)
            final = db.get("tasks", "id", task_id) or {}
            res = final.get("result") or {}
            reply = (res.get("spoken") or res.get("details_markdown") or final.get("error") or "").strip()
            if reply:
                mid = db.new_id("msg")
                yield ev({"type": "TEXT_MESSAGE_START", "messageId": mid, "role": "assistant"})
                words = reply.split(" ")
                for i in range(0, len(words), 4):                # stream in small chunks so it types out
                    yield ev({"type": "TEXT_MESSAGE_CONTENT", "messageId": mid,
                              "delta": " ".join(words[i:i + 4]) + (" " if i + 4 < len(words) else "")})
                    await asyncio.sleep(0.03)
                yield ev({"type": "TEXT_MESSAGE_END", "messageId": mid})
            yield ev({"type": "RUN_FINISHED", "threadId": tid_, "runId": rid})
        except Exception as e:
            log.exception("agui run failed")
            yield ev({"type": "RUN_ERROR", "message": str(e)[:300]})

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


class ScheduleIn(BaseModel):
    title: str = ""
    instruction: str = ""            # empty = a reminder; otherwise Unequal does this at the time
    when_iso: str = ""
    in_minutes: float = 0
    repeat: str = ""


@app.get(f"{API}/schedules", dependencies=[Depends(auth)])
def schedules_list(all: bool = False):
    from . import schedules
    return [schedules.describe(r) for r in schedules.listing(include_finished=all)]


@app.post(f"{API}/schedules", dependencies=[Depends(auth)], status_code=201)
def schedules_add(body: ScheduleIn):
    from . import schedules
    due = schedules.parse_when(body.when_iso, body.in_minutes)
    if due is None:
        raise HTTPException(422, "Give a time (when_iso or in_minutes)")
    try:
        return schedules.describe(schedules.add(body.title, due, instruction=body.instruction, repeat=body.repeat, source="user"))
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.post(f"{API}/schedules/{{schedule_id}}/cancel", dependencies=[Depends(auth)])
def schedules_cancel(schedule_id: str):
    from . import schedules
    done = schedules.cancel(schedule_id)
    if not done:
        raise HTTPException(404, "No such active reminder")
    return schedules.describe(done)


@app.post(f"{API}/schedules/{{schedule_id}}/run", dependencies=[Depends(auth)])
async def schedules_run_now(schedule_id: str):
    """Fire it now (a task: Unequal does it right away). A repeating one keeps its schedule."""
    from . import schedules, sessions
    row = schedules.find(schedule_id)
    if not row or row["status"] != "active":
        raise HTTPException(404, "No such active reminder")
    out = await schedules.fire(row, _scheduled_run, advance=False)
    sessions.add_turn("assistant", out["text"], "", {"schedule_id": row["id"]})
    return out


async def _scheduled_run(instruction: str) -> str:
    """What a scheduled task does when its time comes: exactly what typing the instruction would do."""
    task = await _run_task(TaskIn(instruction=instruction, source="text"), "desktop", "scheduler")
    return ((task.get("result") or {}).get("spoken") or task.get("error") or "").strip()


@app.get(f"{API}/calendar", dependencies=[Depends(auth)])
async def calendar(days: int = 14):
    """Upcoming events for the agenda view: Google Calendar read live (if CALENDAR_ICS_URL is set) plus whatever the
    phone synced. Nothing from Google is copied into memory."""
    import re as _re

    from . import gcal
    now = db.now()
    rows = db.query("SELECT id, content, due_at, meta FROM memories WHERE category = 'calendar' AND status = 'active' "
                    "AND invalid_at IS NULL AND due_at BETWEEN ? AND ? ORDER BY due_at LIMIT 100",
                    [now - 3600, now + max(1, min(days, 90)) * 86400])
    out = []
    for r in rows:
        m = r.get("meta") or {}
        title = m.get("title") or (_re.match(r"Calendar: (.+?) on ", r["content"]) or [None, r["content"]])[1]
        out.append({"id": r["id"], "title": title, "start": r["due_at"], "end": (m.get("end") or 0) / 1000 or None,
                    "where": m.get("location") or "", "who": m.get("attendees") or []})
    live = await gcal.events(days)
    seen = {(e["title"].strip().lower(), round(e["start"] / 60)) for e in live}
    out = [e for e in out if (str(e["title"]).strip().lower(), round(e["start"] / 60)) not in seen]   # same event from both: once
    return {"events": sorted(live + out, key=lambda e: e["start"]), "source": "google" if gcal.configured() else "phone"}


@app.get(f"{API}/logo", dependencies=[Depends(auth)])
async def logo(domain: str = "", name: str = "", brand: str = ""):
    """An icon for a website (its own favicon, fetched once and cached) or a letter tile for a name. Only sites that
    appeared in this session's activity are fetched; anything else gets a letter tile. `brand` serves a known brand's
    mark filled with that brand's color."""
    from fastapi.responses import Response

    from . import brands, logos
    headers = {"Cache-Control": "public, max-age=86400"}
    if brand:
        f = REPO_DIR / "web" / "public" / "logos" / f"{brand}.svg"
        if re.fullmatch(r"[a-z0-9]+", brand) and f.is_file():
            svg = f.read_text(encoding="utf-8").replace("<svg ", f'<svg fill="{brands.BRAND_COLOR.get(brand, "#0a0a0a")}" ', 1)
            return Response(svg, media_type="image/svg+xml", headers=headers)
    d = domain.lower().strip().removeprefix("www.")
    if d and logos.DOMAIN_RE.match(d) and logos.seen_domain(d):
        data, mime = await logos.icon(d)
    else:
        data, mime = logos.monogram(name or (d.split(".")[-2] if "." in d else d) or "?"), "image/svg+xml"
    return Response(data, media_type=mime, headers=headers)


@app.get(f"{API}/session/activity", dependencies=[Depends(auth)])
def session_activity(after: float = 0, window_s: int = 900):
    """Everything Unequal is doing right now, for the progress dropdown: tool steps (with brand + label), team agents,
    and every pending approval (so a question raised mid-run, like a Groww order, always reaches the user).
    `after` limits it to one request (a timestamp taken when the user sent it); default is the last 15 minutes."""
    from . import brands, sessions
    since = max(after, db.now() - window_s) if after else db.now() - window_s
    cur = sessions.current(create=False)
    steps, agents = [], []
    if cur:
        events = db.query("SELECT seq, type, data, ts FROM events WHERE session_id = ? AND ts >= ? AND type IN "
                          "('mcp.call', 'mcp.result', 'web.sources') ORDER BY seq", [cur["id"], since])
        steps = brands.activity(events)
        for a in db.query("SELECT a.id, a.role, a.title, a.instruction, a.status, a.current_operation, a.error, a.output, a.started_at "
                          "FROM agent_runs a JOIN tasks t ON t.id = a.task_id WHERE t.session_id = ? AND a.created_at >= ? "
                          "ORDER BY a.created_at", [cur["id"], since]):
            summary = (a["output"] or {}).get("summary") if isinstance(a.get("output"), dict) else ""
            agents.append({"id": a["id"], "title": a["title"], "status": a["status"], "operation": a.get("current_operation") or "",
                           "summary": summary or "", "error": a.get("error") or "",
                           **brands.agent_info(a["role"], a["title"], a.get("instruction") or "")})
    pending = [{"id": r["id"], "kind": r["kind"], "title": r["title"], "target": r.get("target") or "", "risk": r.get("risk") or "",
                "payload": r.get("payload") or {}, "options": r.get("options") or [], "action_type": r.get("action_type") or "",
                **(brands.style(bb) if (bb := brands.approval_brand(r.get("action_type") or "", r["title"])) else {"color": None, "logo": None}),
                "brand": brands.approval_brand(r.get("action_type") or "", r["title"])}
               for r in db.query("SELECT * FROM approvals WHERE status = 'pending' ORDER BY created_at")]
    handoffs = []                      # "open WhatsApp / SMS / mail with the message ready": one tap, then the user sends it
    if cur:
        for e in db.query("SELECT data, ts FROM events WHERE session_id = ? AND ts >= ? AND type = 'comms.handoff' ORDER BY seq", [cur["id"], since]):
            data = e["data"] if isinstance(e["data"], dict) else {}
            for h in data.get("handoffs") or []:
                link = str(h.get("link") or "")
                if link.startswith(("https://wa.me/", "sms:", "mailto:")):          # only message hand-off schemes
                    handoffs.append({"channel": data.get("channel") or "", "recipient": h.get("recipient") or "", "link": link,
                                     "label": {"whatsapp": "WhatsApp", "sms": "Messages", "email": "Mail"}.get(data.get("channel"), "Message")})
    terminal = {"COMPLETED", "FAILED", "SKIPPED", "CANCELLED"}
    active = any(s["status"] == "running" for s in steps) or any(a["status"] not in terminal for a in agents) or bool(pending)
    return {"now": db.now(), "active": active, "steps": steps, "agents": agents, "approvals": pending, "handoffs": handoffs}


@app.get(f"{API}/session/turns", dependencies=[Depends(auth)])
def session_turns(limit: int = 30):
    """The live conversation (every surface: The Line, web app, phone, voice call), oldest first."""
    from . import sessions
    cur = sessions.current(create=False)
    if not cur:
        return {"session_id": None, "turns": []}
    turns = [{"seq": t["seq"], "role": t["role"], "device": t["device"], "text": t["text"], "ts": t["ts"],
              "surface": (t.get("meta") or {}).get("surface", "")}
             for t in sessions.transcript(cur["id"], limit) if t["role"] in ("user", "assistant") and t["text"]]
    return {"session_id": cur["id"], "turns": turns}


@app.get(f"{API}/sessions", dependencies=[Depends(auth)])
def session_list(limit: int = 20):
    from . import sessions
    cur = sessions.current(create=False)
    return {"current": cur["id"] if cur else None, "sessions": sessions.list_sessions(limit)}


class TargetIn(BaseModel):
    target: str = ""          # desktop | phone | "" (follow the device you ask from)


@app.get(f"{API}/target", dependencies=[Depends(auth)])
def target_get():
    from . import devices
    return {"target": devices.target(), "online": {d: devices.is_online(d) for d in ("desktop", "phone")}}


@app.put(f"{API}/target", dependencies=[Depends(auth)])
def target_set(body: TargetIn):
    from . import devices
    if body.target not in ("desktop", "phone", ""):
        raise HTTPException(422, "target must be desktop, phone or empty")
    return {"target": devices.set_target(body.target), "online": {d: devices.is_online(d) for d in ("desktop", "phone")}}


class ClientLogIn(BaseModel):
    events: list[dict] = []


@app.post(f"{API}/client-log", dependencies=[Depends(auth)])
def client_log_write(body: ClientLogIn):
    from . import clientlog
    return {"logged": clientlog.record(body.events)}


@app.get(f"{API}/client-log", dependencies=[Depends(auth)])
def client_log_read(limit: int = 100, surface: str = ""):
    """The latest screen-side trace (bar / web / phone): what the mic heard and what happened to it, in order."""
    from . import clientlog
    return {"events": clientlog.recent(limit, surface)}


@app.get(f"{API}/clients", dependencies=[Depends(auth)])
def clients_list(request: Request):
    """Every browser or app that has used this server's access token, newest first."""
    from . import clients
    return {"clients": clients.listing(request), "token_set": bool(settings.app_token)}


@app.get(f"{API}/providers", dependencies=[Depends(auth)])
def providers_list():
    """What runs each capability (API or self-hosted), whether it is configured, and whether it is built and tested here."""
    from . import providers
    return {"capabilities": providers.capabilities()}


@app.get(f"{API}/build", dependencies=[Depends(auth)])
def build_id():
    """Which web build is on the server: open pages compare this and reload themselves when it changes."""
    index = REPO_DIR / "web" / "dist" / "index.html"
    return {"build": int(index.stat().st_mtime) if index.is_file() else 0}


@app.get(f"{API}/chats", dependencies=[Depends(auth)])
def chats(limit: int = 30):
    """Conversations for the Chats list (web app and phone): same list everywhere, the current one is flagged."""
    from . import sessions
    cur = sessions.current(create=False)
    return {"current": cur["id"] if cur else None, "chats": sessions.listing(limit)}


@app.post(f"{API}/chats", dependencies=[Depends(auth)], status_code=201)
def chat_new():
    from . import sessions
    s = sessions.new_session()
    bus.publish("session.new", {"id": s["id"]}, actor="user", session_id=s["id"])
    return {"id": s["id"]}


@app.post(f"{API}/chats/{{session_id}}/open", dependencies=[Depends(auth)])
def chat_open(session_id: str):
    from . import sessions
    s = sessions.open_session(session_id)
    if not s:
        raise HTTPException(404, "No such conversation")
    return {"id": s["id"]}


@app.get(f"{API}/sessions/{{session_id}}/trace", dependencies=[Depends(auth)])
def session_trace(session_id: str):
    """Everything in one place: what was said on which device, every tool (MCP) call, every agent and task,
    approvals, devices coming online, queued work — in time order."""
    s = db.get("sessions", "id", session_id)
    if not s:
        raise HTTPException(404, "session not found")
    events = db.query("SELECT seq, task_id, agent_id, actor, type, data, ts FROM events WHERE session_id = ? "
                      "AND type NOT IN ('agent.progress','browser.screenshot','phone.command','ping') ORDER BY seq", [session_id])
    tasks = db.query("SELECT id, instruction, status, source, origin_device, target_device, created_at, updated_at, "
                     "json_extract(result, '$.spoken') AS spoken, error FROM tasks WHERE session_id = ? ORDER BY created_at", [session_id])
    agents = db.query("SELECT a.id, a.task_id, a.role, a.title, a.status, a.started_at, a.finished_at, a.error, "
                      "json_extract(a.output, '$.summary') AS summary FROM agent_runs a JOIN tasks t ON t.id = a.task_id "
                      "WHERE t.session_id = ? ORDER BY a.created_at", [session_id])
    return {"session": s, "events": events, "tasks": tasks, "agents": agents}


@app.get(f"{API}/phone/status", dependencies=[Depends(auth)])
def phone_status():
    from . import phone
    return phone.status()


@app.post(f"{API}/phone/result", dependencies=[Depends(auth)])
async def phone_result(body: PhoneResult):
    from . import phone
    return {"accepted": phone.result(body.cmd_id, body.model_dump())}


# ---- desktop on your phone ------------------------------------------------------------
class DesktopControlIn(BaseModel):
    kind: str
    x: float | None = None
    y: float | None = None
    text: str | None = None
    key: str | None = None


@app.get(f"{API}/desktop/view", response_class=HTMLResponse, dependencies=[Depends(auth)])
def desktop_view(token: str = "", fps: float = 4):
    if not settings.desktop_view:
        raise HTTPException(403, "Desktop view is disabled on this machine")
    from . import desktop
    from html import escape
    return (desktop.VIEWER_HTML.replace("__TOKEN__", escape(token)).replace("__FPS__", str(fps))
            .replace("__CTRL__", "flex" if settings.desktop_control else "none"))


@app.get(f"{API}/desktop/stream", dependencies=[Depends(auth)])
def desktop_stream(fps: float = 4, monitor: int = 1):
    if not settings.desktop_view:
        raise HTTPException(403, "Desktop view is disabled on this machine")
    from fastapi.responses import StreamingResponse
    from . import desktop
    return StreamingResponse(desktop.frames(fps, monitor), media_type="multipart/x-mixed-replace; boundary=frame")


@app.post(f"{API}/desktop/control", dependencies=[Depends(auth)])
def desktop_control(body: DesktopControlIn):
    from . import desktop
    try:
        return desktop.control(body.kind, body.x, body.y, body.text, body.key)
    except PermissionError as e:
        raise HTTPException(403, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))


# ---- artifacts & demo surfaces ---------------------------------------------------------
@app.get("/artifacts/{path:path}", dependencies=[Depends(auth)])
def artifact(path: str):
    root = settings.artifacts_dir.resolve()
    f = (root / path).resolve()
    if root not in f.parents or not f.is_file():
        raise HTTPException(404, "not found")
    return FileResponse(f)


@app.get(f"{API}/evals", dependencies=[Depends(auth)])
def evals():
    """Latest developer-facing eval results (memory eval, red-team, voice benchmark) for the dashboard."""
    import json as _json
    base = Path(__file__).resolve().parent.parent / "eval" / "results"
    out = {}
    for name in ("memory_eval", "redteam", "intent_eval", "agent_eval", "summary"):
        f = base / f"{name}.json"
        if f.exists():
            try:
                out[name] = _json.loads(f.read_text(encoding="utf-8")).get("summary")
            except Exception:
                pass
    return out


@app.get("/overlay", response_class=HTMLResponse)
def overlay():
    """The Line: the floating desktop bar (shown by desktop/the_line.py)."""
    return FileResponse(STATIC / "overlay.html", headers={"Cache-Control": "no-store, max-age=0"})   # never a stale bar


@app.get("/overlay/greeting.wav", include_in_schema=False)
def overlay_greeting():
    return FileResponse(STATIC / "overlay-greeting.wav", media_type="audio/wav")


@app.get("/app", response_class=HTMLResponse)
def web_app(request: Request):
    q = request.query_params
    if (REPO_DIR / "web" / "dist" / "index.html").is_file() and "native" not in q and "classic" not in q:
        from fastapi.responses import RedirectResponse
        return RedirectResponse("/app2/" + (("?" + str(request.url.query)) if request.url.query else ""))
    return FileResponse(STATIC / "app.html")


@app.get("/download/unequal.apk", dependencies=[Depends(auth)])
def download_apk():
    """Install without a cable: open this link on the phone (same Wi-Fi). Serves the locally built debug APK."""
    apk = REPO_DIR / "android" / "app" / "build" / "outputs" / "apk" / "debug" / "app-debug.apk"
    if not apk.is_file():
        raise HTTPException(404, "No APK built yet (run android/gradlew.bat assembleDebug).")
    return FileResponse(apk, media_type="application/vnd.android.package-archive", filename="unequal.apk")


@app.api_route("/copilotkit", methods=["GET", "POST", "OPTIONS"], dependencies=[Depends(auth)])
@app.api_route("/copilotkit/{rest:path}", methods=["GET", "POST", "OPTIONS"], dependencies=[Depends(auth)])
async def copilotkit_proxy(request: Request, rest: str = ""):
    """The React app talks to CopilotKit's runtime through this backend, so one address (and one token) works on the
    laptop, the phone and a hosted server. The runtime itself (web/runtime) only listens locally."""
    import httpx
    from fastapi.responses import StreamingResponse
    url = f"http://127.0.0.1:{os.getenv('COPILOT_PORT', '4000')}/copilotkit" + (f"/{rest}" if rest else "")
    if request.url.query:
        url += "?" + request.url.query
    client = httpx.AsyncClient(timeout=None)
    req = client.build_request(request.method, url, content=await request.body(),
                               headers={k: v for k, v in request.headers.items() if k.lower() not in ("host", "content-length")})
    try:
        r = await client.send(req, stream=True)
    except httpx.HTTPError:
        await client.aclose()
        raise HTTPException(503, "The CopilotKit runtime isn't running (start it with web/runtime/server.mjs).")

    async def body_iter():
        try:
            async for chunk in r.aiter_raw():
                yield chunk
        finally:
            await r.aclose()
            await client.aclose()
    drop = {"content-length", "transfer-encoding", "content-encoding", "connection"}
    return StreamingResponse(body_iter(), status_code=r.status_code,
                             headers={k: v for k, v in r.headers.items() if k.lower() not in drop})


# The React + CopilotKit version of the Talk screen (built from /web). Served only when it has been built.
_WEB_DIST = REPO_DIR / "web" / "dist"
if _WEB_DIST.is_dir():
    from fastapi.staticfiles import StaticFiles

    class _Shell(StaticFiles):
        """The page shell must never be cached (a stale copy kept an old layout on the phone); hashed assets can be."""
        async def get_response(self, path, scope):
            r = await super().get_response(path, scope)
            if (r.headers.get("content-type") or "").startswith("text/html"):
                r.headers["Cache-Control"] = "no-store"
            return r
    app.mount("/app2", _Shell(directory=_WEB_DIST, html=True), name="app2")


@app.get("/demo/tracker", response_class=HTMLResponse)
def demo_tracker():
    return FileResponse(STATIC / "tracker.html")


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    from . import pair
    return HTMLResponse(pair.home_html(request), headers={"Cache-Control": "no-store"})      # home page with the pairing QR


@app.get("/pair", response_class=HTMLResponse)
def pair_page(request: Request):
    from . import pair
    return pair.pair_page(request)


@app.get(f"{API}/pair/qr.svg")
def pair_qr(request: Request):
    from . import pair
    return pair.qr_response(request)


def run() -> None:
    import uvicorn
    # loop="none": keep asyncio's default loop (Proactor on Windows) so Playwright can spawn the browser.
    server = uvicorn.Server(uvicorn.Config(app, host=settings.host, port=settings.port, loop="none", ws="websockets"))
    asyncio.run(server.serve())


if __name__ == "__main__":
    run()
