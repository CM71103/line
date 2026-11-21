"""Unequal's capabilities as MCP tools, served by the backend at /mcp (SSE).

The live voice agent calls these while it talks: simple asks happen instantly, big jobs spawn parallel agents in the
background, and work for an offline device is queued until it comes online (with approval). Every call is traced
into the current session (args, result, duration, device) for the trace page. Any MCP client can use the same tools;
the safety rules (approvals, policy gate, memory quarantine) live in the backend, so they apply to every caller."""

from __future__ import annotations

import functools
import inspect
import json
import time
import webbrowser

try:  # MCP SDK v1 name
    from mcp.server.fastmcp import FastMCP
except ImportError:  # MCP SDK v2 renamed FastMCP -> MCPServer (same decorator API)
    from mcp.server.mcpserver import MCPServer as FastMCP

from . import approvals, browser_use_runner, db, devices, indic_itn, memory, names, phone, sessions
from .agents.research_agent import search as web_search
from .events import bus
from .supervisor import Plan, PlanStep, supervisor

INSTRUCTIONS = ("Unequal: a voice-first personal agent for an Indian user with a phone and a laptop. Use these tools "
                "to act on either device, browse visibly or in the background, recall personal memory, and run or "
                "queue multi-agent tasks.")
mcp = FastMCP("unequal", instructions=INSTRUCTIONS)


def _j(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, default=str)


def traced(fn):
    """Record every tool call in the session trace: args, result, duration, device, errors."""
    sig = inspect.signature(fn)

    def named(args, kwargs):
        """Accept positional calls too (tool(url) as well as tool(url=url)); the trace always records names."""
        return dict(sig.bind(*args, **kwargs).arguments) if args else kwargs

    def start(kwargs):
        bus.publish("mcp.call", {"tool": fn.__name__, "args": {k: str(v)[:300] for k, v in kwargs.items()},
                                 "device": devices.active()}, actor="mcp")
        return time.perf_counter()

    def end(t0, result=None, error=None):
        bus.publish("mcp.result", {"tool": fn.__name__, "ok": error is None, "ms": int((time.perf_counter() - t0) * 1000),
                                   "result": (str(result)[:600] if error is None else str(error)[:300])}, actor="mcp")

    if inspect.iscoroutinefunction(fn):
        @functools.wraps(fn)
        async def aw(*args, **kwargs):
            kwargs = named(args, kwargs)
            t0 = start(kwargs)
            try:
                r = await fn(**kwargs)
                end(t0, r)
                return r
            except Exception as e:
                end(t0, error=e)
                raise
        return aw

    @functools.wraps(fn)
    def sw(*args, **kwargs):
        kwargs = named(args, kwargs)
        t0 = start(kwargs)
        try:
            r = fn(**kwargs)
            end(t0, r)
            return r
        except Exception as e:
            end(t0, error=e)
            raise
    return sw


def tool(fn):
    return mcp.tool()(traced(fn))


# ---- where am I / devices ----------------------------------------------------------------------------
@tool
def my_devices() -> str:
    """Which of the user's devices are online and which one they are talking from right now."""
    return _j({"devices": devices.status(), "user_is_on": devices.active() or "unknown"})


@tool
def do_on_device(device: str, instruction: str) -> str:
    """Run a job on a specific device: device is "desktop" (laptop/PC) or "phone". If that device is offline (e.g. the
    laptop is closed while travelling), the job is QUEUED with this conversation's context and the user is asked to
    approve it as soon as the device is back. Use whenever the user says 'on my PC/laptop/phone'."""
    device = "desktop" if device.lower() in ("pc", "laptop", "computer", "desktop", "mac") else "phone" if "phone" in device.lower() else device
    s = sessions.current()
    if devices.is_online(device):
        t = supervisor.submit(instruction, source="voice", session_id=s["id"], origin_device=devices.active(),
                              target_device=device)
        return _j({"task_id": t["id"], "status": "started", "device": device})
    t = devices.queue(instruction, device, session_id=s["id"], origin_device=devices.active(),
                      context=sessions.transcript_text(s["id"], 20))
    return _j({"task_id": t["id"], "status": "queued", "device": device,
               "note": f"Your {device} is offline. I'll ask you to approve this the moment it's back online."})


@tool
def pending_tasks() -> str:
    """Everything still to do, MOST IMPORTANT FIRST (ranked by this user's own priorities, with reasons), plus
    anything waiting for the user's approval. Read the order and reasons out when asked 'what's pending'."""
    from . import knowledge
    ranked = [{"id": x["id"], "title": x["title"], "device": x.get("device"), "why": x["why"], "score": x["score"]}
              for x in knowledge.prioritized(None)[:10]]
    asks = db.query("SELECT id, title, kind FROM approvals WHERE status = 'pending' ORDER BY created_at")
    return _j({"pending_ranked": ranked, "waiting_for_your_ok": asks})


@tool
def do_pending_tasks(device: str = "", first: str = "") -> str:
    """'Do all my pending tasks': starts them in the user's priority order on this device (max 3 agents at a time).
    If the user names one to do first, pass part of its title as `first` and it jumps the queue (and Unequal learns
    that preference)."""
    from . import knowledge, router
    dev = device or devices.active() or "desktop"
    dev = "desktop" if dev.lower() in ("pc", "laptop", "computer", "mac") else dev
    if first:
        ranked = knowledge.prioritized(dev)
        hit = next((x for x in ranked if first.lower() in x["title"].lower()), None)
        if hit:
            knowledge.log_choice(hit["id"], [x["id"] for x in ranked if x["id"] != hit["id"]])
            knowledge.set_commitment(hit["id"], importance=5)
    return _j({"reply": router.run_pending(dev)})


@tool
def add_todo(title: str, device: str = "", importance: int = 3, for_person: str = "") -> str:
    """Add something the user has to do (a commitment) — 'remind me to', 'I need to', 'I promised X I'd…'.
    importance 1-5; device 'desktop'/'phone' if it must happen there."""
    from . import knowledge
    c = knowledge.add_commitment(title, device=device or None, importance=importance, person=for_person or None,
                                 session_id=sessions.current_id(), source="voice")
    return _j({"id": c["id"], "status": "added"})


@tool
def about_me() -> str:
    """What Unequal knows about the user: identity, priorities, routines, preferences, communication style."""
    from . import knowledge
    return _j({"user_model": knowledge.user_model()})


@tool
def update_about_me(field: str, value: str) -> str:
    """Change what Unequal knows about the user when they say so ('I prefer Telugu', 'family comes first',
    'I wake up at 6'). field is one of: language, communication_style, routine, constraint, priority:<category>
    (value 1-5, categories: work, family, health, money, personal)."""
    from . import knowledge
    f = field.strip().lower()
    if f.startswith("priority:"):
        patch = {"priorities": {f.split(":", 1)[1]: max(1, min(5, int(value)))}}
    elif f in ("routine", "routines"):
        patch = {"routines": [value]}
    elif f in ("constraint", "constraints"):
        patch = {"constraints": [value]}
    elif f == "language":
        patch = {"preferences": {"reply_language": value}}
    else:
        patch = {f: value}
    knowledge.update_user_model(patch, source="user (voice)")
    return _j({"updated": patch})


@tool
def answer_approval(approval_id: str, approve: bool, choice: str = "") -> str:
    """Record the user's spoken decision on a pending approval or question. Only call this after the user clearly
    said yes/no (or picked an option) out loud in this conversation — never on your own judgement."""
    try:
        approvals.decide(approval_id, approve, choice or None, note="decided by voice")
        return "Done."
    except Exception as e:
        return f"Couldn't record that: {e}"


# ---- laptop ----------------------------------------------------------------------------------------
@tool
async def open_on_laptop(task: str) -> str:
    """Open and use a website in a VISIBLE browser on the laptop so the user can watch (browser-use). Phrase `task` as
    the end goal, e.g. "Open youtube.com and play the first Arijit Singh song"."""
    if not devices.is_online("desktop") and devices.status():
        return do_on_device(device="desktop", instruction=task)
    return await browser_use_runner.run(task, headless=False)


@tool
def browse_in_background(task: str) -> str:
    """Do a web job in a HEADLESS background browser while the user keeps talking or does something else; the result
    is reported back when done (e.g. "find the cheapest Friday flight HYD to BLR", "check the Nifty top gainers")."""
    plan = Plan(language="en-IN", intent_english=task,
                steps=[PlanStep(id="s1", agent="webjob", title="Background web job", instruction=task)])
    t = supervisor.submit(task, source="voice", plan=plan)
    return _j({"task_id": t["id"], "status": "started in background"})


@tool
def send_link_to_laptop(url: str) -> str:
    """Open a link on the laptop (e.g. something found on the phone)."""
    if devices.status() and not devices.is_online("desktop"):
        out = json.loads(do_on_device(device="desktop", instruction=f"Open {url}"))
        return out.get("note") or "Queued for your laptop."
    return "Opened on the laptop." if webbrowser.open(url) else "Couldn't open the link on your laptop."


# ---- phone -----------------------------------------------------------------------------------------
@tool
async def open_on_phone(app: str, search: str = "") -> str:
    """Open an app on the user's PHONE, optionally straight into a search (YouTube, Play Store, Maps, Spotify...).
    Instant. Use do_on_phone for anything that needs several taps."""
    try:
        if search:
            await phone.command("search_in_app", {"app": app, "package": None, "query": search})
            return f"Opened {app} on the phone and searched for “{search}”."
        await phone.command("open_app", {"app": app, "package": None})
        return f"Opened {app} on the phone."
    except Exception as e:
        return f"Couldn't use the phone: {e}"


@tool
def do_on_phone(goal: str) -> str:
    """Do a multi-step job on the user's phone (e.g. "play the first Arijit Singh result on YouTube", "check my Swiggy
    order"). Runs in the background; returns a task id."""
    plan = Plan(language="en-IN", intent_english=goal,
                steps=[PlanStep(id="s1", agent="phone", title="Use the phone", instruction=goal)])
    t = supervisor.submit(goal, source="voice", plan=plan, target_device="phone")
    return _j({"task_id": t["id"], "status": "started"})


@tool
async def read_phone_screen() -> str:
    """What is on the phone's screen right now (app and visible text)."""
    try:
        snap = await phone.command("snapshot")
        texts = [n.get("text") or n.get("desc") for n in snap.get("nodes", []) if n.get("text") or n.get("desc")]
        return _j({"app": snap.get("package"), "visible": texts[:40]})
    except Exception as e:
        return f"Couldn't read the phone: {e}"


@tool
async def send_link_to_phone(url: str) -> str:
    """Open a link on the phone (e.g. a page or file found on the laptop)."""
    try:
        await phone.command("open_url", {"url": url})
        return "Opened on the phone."
    except Exception as e:
        return f"Couldn't reach the phone: {e}"


# ---- knowledge ---------------------------------------------------------------------------------------
@tool
async def search_web(query: str) -> str:
    """Search the public web (Tavily when configured). Returns the top results with titles, snippets and links."""
    import httpx
    async with httpx.AsyncClient(timeout=15) as client:
        hits = await web_search(client, query)
    return _j([{"title": h["title"], "snippet": h.get("snippet", "")[:300], "url": h["url"]} for h in hits[:5]])


@tool
def ask_memory(question: str) -> str:
    """Recall what Unequal knows about the user's life: people, bills, appointments, calls, promises, preferences.
    If `facts` is empty, say you don't know — never guess."""
    facts, ms = memory.search(question, limit=6, include_sensitive=True, with_timing=True)
    _, hits = names.find_names(question)
    people = [{"heard": h.span, "candidates": h.names, "ambiguous": h.ambiguous} for h in hits]
    return _j({"facts": [{"fact": f["content"], "source": f["source"]} for f in facts if f["score"] >= 0.9],
               "people": people, "understood": indic_itn.annotate(question)["entities"], "recall_ms": ms})


@tool
def whats_due(days: int = 7) -> str:
    """What needs the user soon: bills, appointments, events and deliveries in the next `days` days."""
    a = memory.attention(days)
    return _j({"due": [{"what": m["content"], "in_days": m["due_in_days"]} for m in a["due"]],
               "needs_confirmation": len(a["proposals"]), "blocked_threats": len(a["quarantined"])})


@tool
def remember(fact: str) -> str:
    """Save something the user explicitly asked you to remember about them."""
    m = memory.add_memory(fact, category="semantic", source="user")
    return f"Remembered: {m['content']}"


@tool
def session_recap() -> str:
    """What has been said and done in this session so far, across phone and laptop."""
    s = sessions.current()
    tasks = db.query("SELECT instruction, status, target_device FROM tasks WHERE session_id = ? ORDER BY created_at", [s["id"]])
    return _j({"devices_used": s["devices"], "conversation": sessions.transcript_text(s["id"], 20), "tasks": tasks})


# ---- multi-agent tasks -----------------------------------------------------------------------------
@tool
def run_task(instruction: str) -> str:
    """Start a bigger job that spawns several agents in parallel (research, browsers, phone, documents, email,
    reminders). Returns immediately with a task id; agents keep working and progress is narrated."""
    t = supervisor.submit(instruction, source="voice")
    return _j({"task_id": t["id"], "status": "started"})


@tool
def task_status(task_id: str) -> str:
    """Progress of a task: which agents are working, what they found, anything waiting for the user's approval."""
    t = db.get("tasks", "id", task_id)
    if not t:
        return _j({"error": "no such task"})
    agents = db.query("SELECT title, role, status, current_operation FROM agent_runs WHERE task_id = ?", [task_id])
    waiting = db.query("SELECT title FROM approvals WHERE task_id = ? AND status = 'pending'", [task_id])
    return _j({"status": t["status"], "result": (t["result"] or {}).get("spoken"), "error": t["error"],
               "agents": agents, "waiting_for_user": [w["title"] for w in waiting]})
