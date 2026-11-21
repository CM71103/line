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
_browser = None
_llm = None
_lock = asyncio.Lock()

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


async def _get():
    global _browser, _llm
    async with _lock:
        if _browser is None:
            from browser_use import Browser
            _browser = Browser(headless=settings.browser_headless, keep_alive=True)
        if _llm is None:
            _llm = _make_llm()
    return _browser, _llm


async def run(task: str, max_steps: int = 15) -> str:
    try:
        from browser_use import Agent
    except ImportError as e:
        return f"browser-use isn't installed on this machine ({e})."
    browser, llm = await _get()
    if llm is None:
        return "No model is configured for the browser yet — add OPENAI_API_KEY (or another provider) to .env."
    log.info("browser-use task: %s", task)
    try:
        agent = Agent(task=task + GUARD, llm=llm, browser=browser)
        history = await agent.run(max_steps=max_steps)
        return history.final_result() or f"Done: {task}"
    except Exception as e:
        log.exception("browser-use failed")
        return f"The browser ran into a problem: {e}"
