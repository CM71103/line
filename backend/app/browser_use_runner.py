"""browser-use on the user's laptop: one persistent, VISIBLE browser that the voice agent drives ("open YouTube and
play Arijit"). The model behind it follows the same provider order as the rest of Unequal (OpenAI -> compatible ->
Bedrock). browser-use acts autonomously, so the task is wrapped with hard rules: never pay, send, buy, delete or
submit forms — stop and report instead (those actions go through Unequal's approval flow)."""

from __future__ import annotations

import asyncio
import logging
import os

from .config import settings

log = logging.getLogger("equal.browser_use")
_browsers: dict[bool, object] = {}   # headless? -> Browser (one visible, one headless for background jobs)
_llm = None
_lock = asyncio.Lock()
_headless_sem = asyncio.Semaphore(2)  # background jobs in parallel, bounded

GUARD = ("\n\nRules: never enter passwords, OTPs or card/UPI details; never pay, buy, send messages, delete anything "
         "or submit forms. If the goal needs one of those, stop and say what is needed. Stop as soon as the goal is "
         "reached and reply with one short sentence about what is on screen.")


def _make_llm():
    from browser_use import ChatOpenAI
    if settings.openai_api_key:
        return ChatOpenAI(model=os.getenv("BROWSER_USE_MODEL", "gpt-4.1-mini"), api_key=settings.openai_api_key)
    if settings.compat_api_key and settings.compat_base_url:
        return ChatOpenAI(model=settings.compat_fast_model or settings.compat_smart_model,
                          api_key=settings.compat_api_key, base_url=settings.compat_base_url)
    try:  # Claude on Bedrock, if browser-use's Bedrock wrapper is available in this version
        from browser_use import ChatAnthropicBedrock  # type: ignore
        return ChatAnthropicBedrock(model=settings.bedrock_fast_model, aws_region=settings.aws_region)
    except Exception:
        return None


async def _get(headless: bool):
    global _llm
    async with _lock:
        if headless not in _browsers:
            from browser_use import Browser
            _browsers[headless] = Browser(headless=headless, keep_alive=True)
        if _llm is None:
            _llm = _make_llm()
    return _browsers[headless], _llm


async def run(task: str, max_steps: int = 15, headless: bool = False, on_step=None) -> str:
    """Visible (default): the user watches it on the laptop. Headless: a background job that reports back."""
    try:
        from browser_use import Agent
    except ImportError as e:
        return f"browser-use isn't installed on this machine ({e})."
    browser, llm = await _get(headless or settings.browser_headless)
    if llm is None:
        return "No model is configured for the browser yet — add OPENAI_API_KEY (or another provider) to .env."
    log.info("browser-use (%s) task: %s", "headless" if headless else "visible", task)

    async def _step_hook(agent):  # report each step to the trace
        if on_step:
            try:
                st = agent.state
                on_step(getattr(st, "n_steps", None), str(getattr(getattr(st, "last_model_output", None), "next_goal", ""))[:200])
            except Exception:
                pass
    try:
        agent = Agent(task=task + GUARD, llm=llm, browser=browser)
        if headless:
            async with _headless_sem:
                history = await agent.run(max_steps=max_steps, on_step_end=_step_hook)
        else:
            history = await agent.run(max_steps=max_steps, on_step_end=_step_hook)
        return history.final_result() or f"Done: {task}"
    except TypeError:  # older browser-use without on_step_end
        history = await Agent(task=task + GUARD, llm=llm, browser=browser).run(max_steps=max_steps)
        return history.final_result() or f"Done: {task}"
    except Exception as e:
        log.exception("browser-use failed")
        return f"The browser ran into a problem: {e}"
