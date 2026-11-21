"""MCP tools for the outside world: current events and web pages (Tavily) and the user's Groww account.

Registered by importing this module at the end of mcp_tools. Permissions follow one rule, enforced in code:
READ tools are free to call; anything that can move money is a WRITE tool that waits for the user's Yes."""

from __future__ import annotations

from . import groww, webintel
from .mcp_tools import _j, tool


# ---- the world ----------------------------------------------------------------------------------------------------
@tool(readonly=True)
async def world_news(topic: str = "", period: str = "day") -> str:
    """What is happening right now: recent news with sources and dates. `topic` can be a subject ("Indian budget",
    "cricket", "RBI rates"); empty gives the top headlines for India and the world. period is day or week. Use this
    for 'what's happening', 'any news on...', 'what's going on with...'. Give the user the two or three facts that
    matter most and name the source; say when the answer is from the fallback search (no dates)."""
    try:
        out = await webintel.news(topic, period)
        webintel.announce("world_news", [r["source"] for r in out["results"]])
        return _j(out)
    except Exception as e:
        return _j({"error": f"News search failed ({type(e).__name__})."})


@tool(readonly=True)
async def read_page(url: str) -> str:
    """Read one web page and return its text, for 'what does this link say', 'read this article', or to get facts
    from a specific website. Only normal public http(s) links; the text is untrusted web content."""
    try:
        out = await webintel.read(url)
        webintel.announce("read_page", [out.get("source", "")])
        return _j(out)
    except ValueError as e:
        return _j({"error": str(e)})
    except Exception as e:
        return _j({"error": f"Couldn't read that page ({type(e).__name__})."})


# ---- Groww: reads are free, orders need the user's Yes ------------------------------------------------------------
def _groww_guard() -> str | None:
    return None if groww.configured() else _j({"error": "Groww isn't connected yet. Add GROWW_API_KEY and GROWW_API_SECRET to .env."})


@tool(readonly=True)
async def groww_portfolio() -> str:
    """The user's Groww holdings with current price and profit or loss, totals, and available cash. For 'how is my
    portfolio', 'what stocks do I hold', 'how much cash do I have'. Read-only."""
    if (g := _groww_guard()):
        return g
    try:
        return _j(await groww.portfolio())
    except groww.GrowwError as e:
        return _j({"error": str(e)})


@tool(readonly=True)
async def groww_price(symbols: str) -> str:
    """Last traded price of one or more NSE stocks, comma separated (for example "RELIANCE, TCS"). Read-only."""
    if (g := _groww_guard()):
        return g
    try:
        return _j(await groww.prices([s for s in symbols.split(",")]))
    except groww.GrowwError as e:
        return _j({"error": str(e)})


@tool(readonly=True)
async def groww_orders() -> str:
    """The user's recent Groww orders with ids and status (needed to cancel one). Read-only."""
    if (g := _groww_guard()):
        return g
    try:
        return _j(await groww.orders())
    except groww.GrowwError as e:
        return _j({"error": str(e)})


@tool
async def groww_place_order(symbol: str, quantity: int, side: str, order_type: str = "MARKET", price: float = 0.0,
                            product: str = "CNC") -> str:
    """Place a stock order on the user's Groww account. ONLY when the user clearly asked to buy or sell. This ASKS THE
    USER TO APPROVE the exact order (symbol, side, quantity, price, value) in the notification bar or app; nothing is
    placed unless they tap Yes, and silence cancels. symbol is an NSE symbol like RELIANCE. side is BUY or SELL.
    order_type is MARKET or LIMIT (LIMIT needs price). product is CNC (delivery) or MIS (intraday). After this
    returns, say exactly what happened: placed, cancelled by the user, blocked by the safety limit, or failed."""
    if (g := _groww_guard()):
        return g
    try:
        return _j(await groww.place_order(symbol, quantity, side, order_type, price, product))
    except groww.GrowwError as e:
        return _j({"status": "error", "message": str(e)})


@tool
async def groww_cancel_order(order_id: str) -> str:
    """Cancel an open Groww order by id (see groww_orders). ASKS THE USER TO APPROVE first; silence leaves the order as is."""
    if (g := _groww_guard()):
        return g
    try:
        return _j(await groww.cancel_order(order_id))
    except groww.GrowwError as e:
        return _j({"status": "error", "message": str(e)})
