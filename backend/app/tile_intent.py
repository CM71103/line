"""Fast path (~1 ms, no model) for "open 4 browsers", "open youtube, gmail and maps side by side", "split my screen in quarters".

The model is never asked: it once sent "open 4 browsers" to the team of agents (17 s, failed). This answers in about 2 s.
"""
from __future__ import annotations

import re
import sys

_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
        "a couple of": 2, "couple of": 2, "both": 2}
_N = r"(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|a couple of|couple of)"
_BROWSERS = r"(?:chrome|brave|edge|firefox)"
_COUNTED = re.compile(rf"\b(?:open|launch|start|give me|show)\s+(?:me\s+)?{_N}\s+(?:new\s+)?(?:{_BROWSERS}\s+)?"
                      rf"(?:browsers?|browser windows?|windows|tabs|{_BROWSERS}s?)\b", re.I)
_SPLIT = re.compile(rf"\bsplit (?:my |the )?screen (?:in|into) {_N}\b|\b(?:in|into) quarters\b", re.I)
_SIDE = re.compile(r"\b(?:side by side|next to each other|in (?:a )?grid|tiled?|split screen)\b", re.I)
_SITES_OPEN = re.compile(r"\bopen\s+(.+?)\s+(?:side by side|next to each other|in (?:a )?grid|tiled|split screen|in quarters)\b", re.I)
_WHICH = re.compile(rf"\b(?:in|on|using|with)\s+({_BROWSERS})\b|\b({_BROWSERS})\b", re.I)
_WITH_SITES = re.compile(r"\b(?:with|showing|for|of)\s+(.+)$", re.I)

KNOWN = {
    "youtube": "https://www.youtube.com/", "gmail": "https://mail.google.com/", "mail": "https://mail.google.com/",
    "maps": "https://maps.google.com/", "google maps": "https://maps.google.com/", "spotify": "https://open.spotify.com/",
    "whatsapp": "https://web.whatsapp.com/", "instagram": "https://www.instagram.com/", "netflix": "https://www.netflix.com/",
    "linkedin": "https://www.linkedin.com/", "github": "https://github.com/", "x": "https://x.com/", "twitter": "https://x.com/",
    "google": "https://www.google.com/", "chatgpt": "https://chatgpt.com/", "claude": "https://claude.ai/",
    "calendar": "https://calendar.google.com/", "drive": "https://drive.google.com/", "news": "https://news.google.com/",
    "groww": "https://groww.in/", "amazon": "https://www.amazon.in/", "flipkart": "https://www.flipkart.com/",
}


def _count(word: str) -> int:
    word = word.lower().strip()
    return int(word) if word.isdigit() else _NUM.get(word, 0)


def _sites(chunk: str) -> list[str]:
    chunk = re.sub(r"\b(?:on|in|using)\s+(?:my\s+)?(?:pc|laptop|computer|desktop)\b.*$", "", chunk, flags=re.I)
    chunk = re.sub(rf"\b(?:in|on|using)\s+{_BROWSERS}\b", "", chunk, flags=re.I)
    parts = [p.strip(" .!?").lower() for p in re.split(r",|\band\b|&|\+", chunk) if p.strip(" .!?")]
    urls = []
    for p in parts:
        p = re.sub(r"^(?:the|a|an|my)\s+", "", p)
        if p in KNOWN:
            urls.append(KNOWN[p])
        elif re.fullmatch(r"[\w-]+(?:\.[\w-]+)+(?:/\S*)?", p):
            urls.append(p if p.startswith("http") else "https://" + p)
        else:
            return []          # something we can't map to a site: let the agent handle it
    return urls


def parse(text: str) -> dict | None:
    """{"count": n, "urls": [...], "browser": ""} when the request is clearly "open N windows tiled"; else None."""
    t = text.strip()
    if re.search(r"\b(?:phone|mobile)\b", t, re.I):
        return None
    browser = ""
    m = _WHICH.search(t)
    if m:
        browser = (m.group(1) or m.group(2) or "").lower()
    m = _COUNTED.search(t)
    if m:
        n = _count(m.group(1))
        rest = t[m.end():]
        w = _WITH_SITES.search(rest)
        urls = _sites(w.group(1)) if w else []
        if w and not urls and w.group(1).strip():
            return None
        return {"count": max(n, len(urls)), "urls": urls, "browser": browser} if 1 < max(n, len(urls)) <= 9 else None
    m = _SPLIT.search(t)
    if m:
        n = _count(m.group(1)) if m.group(1) else 4
        return {"count": n, "urls": [], "browser": browser} if 1 < n <= 9 else None
    m = _SITES_OPEN.search(t)
    if m and _SIDE.search(t):
        urls = _sites(m.group(1))
        if len(urls) >= 2:
            return {"count": len(urls), "urls": urls[:9], "browser": browser}
    return None


async def try_handle(text: str, device: str) -> str | None:
    """Spoken reply when handled, else None."""
    if sys.platform != "win32":
        return None
    from . import devices
    if devices.target() == "phone" or (device == "phone" and devices.target() != "desktop"):
        return None
    req = parse(text)
    if not req:
        return None
    import asyncio
    import json
    from .tools_ext import open_windows_side_by_side
    out = json.loads(await open_windows_side_by_side(count=req["count"], urls=req["urls"] or None, browser=req["browser"]))
    if out.get("error"):
        return out["error"]
    n = out.get("windows", 0)
    if not n:
        return "I couldn't open the windows."
    shape = {2: "side by side", 3: "in three columns", 4: "in quarters"}.get(n, f"in a {out.get('layout', '')} grid")
    return f"Done: {n} {out.get('browser', 'browser').title()} windows, {shape}."
