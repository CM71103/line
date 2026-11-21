"""Background web job: browser-use in a HEADLESS browser that works while the user does something else and reports
back (e.g. "find the cheapest Hyderabad–Bengaluru flight on Friday", "collect today's Sensex movers")."""

from __future__ import annotations

from .. import browser_use_runner
from .base import WorkerContext, WorkerError


async def run(ctx: WorkerContext) -> dict:
    ctx.op("Working in a background browser")

    def on_step(n, goal):
        ctx.op(f"Step {n}: {goal}" if goal else f"Step {n}", step=n)

    result = await browser_use_runner.run(ctx.instruction, headless=True, max_steps=25, on_step=on_step)
    if result.startswith(("No model is configured", "browser-use isn't installed", "The browser ran into a problem")):
        raise WorkerError(result)
    ctx.tool("browser_use.headless", ctx.instruction[:200], result[:300])
    return {"summary": result, "mode": "headless"}
