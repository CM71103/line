"""Unequal's capabilities as MCP tools (FastMCP), served by the backend at /mcp (SSE).

The live voice agent calls these while it talks, so simple asks ("open YouTube", "what's due?") happen instantly,
and big jobs ("check the tracker and mail Priya a deck") start the parallel agents in the background. Any MCP client
(Claude Desktop, Claude Code, ...) can use the same tools. Safety rules stay in the backend: approvals, the policy
gate and memory quarantine apply no matter who calls."""

from __future__ import annotations

import json

try:  # MCP SDK v1 name
    from mcp.server.fastmcp import FastMCP
except ImportError:  # MCP SDK v2 renamed FastMCP -> MCPServer (same decorator API)
    from mcp.server.mcpserver import MCPServer as FastMCP

from . import browser_use_runner, db, indic_itn, memory, names, phone
from .agents.research_agent import search as web_search
from .supervisor import Plan, PlanStep, supervisor

INSTRUCTIONS = ("Unequal: a voice-first personal agent for an Indian user. Use these tools to act on the user's "
                "laptop and phone, search the web, recall personal memory and run multi-agent tasks.")

mcp = FastMCP("unequal", instructions=INSTRUCTIONS)


def _j(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, default=str)


@mcp.tool()
async def open_on_laptop(task: str) -> str:
    """Open and use a website in a VISIBLE browser on the user's laptop (browser-use). Phrase `task` as the end goal,
    e.g. "Open youtube.com and play the first Arijit Singh song" or "Open my Gmail". Takes a few seconds."""
    return await browser_use_runner.run(task)


@mcp.tool()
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


@mcp.tool()
async def do_on_phone(goal: str) -> str:
    """Do a multi-step job on the user's phone (e.g. "play the first Arijit Singh result on YouTube", "check my Swiggy
    order"). Runs in the background; returns a task id — check it with task_status."""
    plan = Plan(language="en-IN", intent_english=goal,
                steps=[PlanStep(id="s1", agent="phone", title="Use the phone", instruction=goal)])
    t = supervisor.submit(goal, source="voice", plan=plan)
    return _j({"task_id": t["id"], "status": "started", "note": "Working on the phone now."})


@mcp.tool()
async def search_web(query: str) -> str:
    """Search the public web (Tavily when configured). Returns the top results with titles, snippets and links."""
    import httpx
    async with httpx.AsyncClient(timeout=15) as client:
        hits = await web_search(client, query)
    return _j([{"title": h["title"], "snippet": h.get("snippet", "")[:300], "url": h["url"]} for h in hits[:5]])


@mcp.tool()
def ask_memory(question: str) -> str:
    """Recall what Unequal knows about the user's life: people, bills, appointments, calls, promises, preferences.
    Returns the relevant facts with their source. If `facts` is empty, say you don't know — never guess."""
    facts, ms = memory.search(question, limit=6, include_sensitive=True, with_timing=True)
    _, hits = names.find_names(question)
    people = [{"heard": h.span, "candidates": h.names, "ambiguous": h.ambiguous} for h in hits]
    return _j({"facts": [{"fact": f["content"], "source": f["source"]} for f in facts if f["score"] >= 0.9],
               "people": people, "understood": indic_itn.annotate(question)["entities"], "recall_ms": ms})


@mcp.tool()
def whats_due(days: int = 7) -> str:
    """What needs the user soon: bills, appointments, events and deliveries in the next `days` days."""
    a = memory.attention(days)
    return _j({"due": [{"what": m["content"], "in_days": m["due_in_days"]} for m in a["due"]],
               "needs_confirmation": len(a["proposals"]), "blocked_threats": len(a["quarantined"])})


@mcp.tool()
def remember(fact: str) -> str:
    """Save something the user explicitly asked you to remember about them."""
    m = memory.add_memory(fact, category="semantic", source="user")
    return f"Remembered: {m['content']}"


@mcp.tool()
def run_task(instruction: str) -> str:
    """Start a bigger job that needs several agents in parallel (research, browser, documents, email, reminders, phone).
    Returns immediately with a task id; the agents keep working. Use task_status to follow progress."""
    t = supervisor.submit(instruction, source="voice")
    return _j({"task_id": t["id"], "status": "started"})


@mcp.tool()
def task_status(task_id: str) -> str:
    """Progress of a task: which agents are working, what they found, anything waiting for the user's approval."""
    t = db.get("tasks", "id", task_id)
    if not t:
        return _j({"error": "no such task"})
    agents = db.query("SELECT title, status, current_operation FROM agent_runs WHERE task_id = ?", [task_id])
    waiting = db.query("SELECT title FROM approvals WHERE task_id = ? AND status = 'pending'", [task_id])
    return _j({"status": t["status"], "result": (t["result"] or {}).get("spoken"), "error": t["error"],
               "agents": agents, "waiting_for_user": [w["title"] for w in waiting]})
