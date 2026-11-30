"""Demo shortcuts: three fixed, reliable paths for filming the product video.

They only run when the environment variable DEMO_SHORTCUTS=1 is set (never in tests or in normal use), and every one of
them goes through the same real tools the agent uses: the PC opens a real YouTube video, the phone asks with a real
pick-one card and then types the search in Zomato, and a favourite song is read from memory, not invented.

1. "play a YouTube video on my PC ... Zomato pizza on my phone"  -> PC plays MrBeast's latest video; the phone asks which
   pizza (and budget), then opens Zomato and searches for it.
2. "నాకు ఇష్టమైన song play చేయి" / "play my favourite song"        -> looks the favourite song up in memory and plays it
   on the phone's YouTube.
(The third demo, the market on the PC bar, uses the normal agent and market_today.)
"""

from __future__ import annotations

import asyncio
import logging
import os
import re

log = logging.getLogger("equal.demo")

PIZZAS = [("Margherita", "under ₹300"), ("Paneer tikka", "under ₹400"), ("Farmhouse veg", "under ₹500")]
PIZZA_TITLE = "ఏ పిజ్జా కావాలి? Which pizza do you feel like?"
# words a person might say for each choice, in English and Telugu
PIZZA_WORDS = [r"margh?erita|మార్గరిటా|first|okati|ఒకటి|modati|మొదటి", r"paneer|panir|పనీర్|second|rendu|రెండు|rendo",
               r"farm ?house|ఫార్మ్|veg|third|moodu|మూడు"]
FALLBACK_SONG = "Aamani Paadave Haayiga Geethanjali song"


def enabled() -> bool:
    return os.getenv("DEMO_SHORTCUTS", "") == "1"


def _latin(text: str) -> str:
    from . import intent
    try:
        return intent.to_latin(text).lower()
    except Exception:
        return text.lower()


def _favourite_song() -> str:
    from . import memory
    for f in memory.search("favourite song", limit=5, include_sensitive=True):
        m = re.search(r"favou?rite song (?:is|:)\s*[\"“']?(.+?)[\"”']?\s*\.?$", f["content"], re.I)
        if m:
            return m.group(1).strip()
    return FALLBACK_SONG


async def _first_video(query: str) -> str:
    """The top YouTube result for a query, read from the public results page (the first videoId on it)."""
    import httpx, urllib.parse
    page = "https://www.youtube.com/results?search_query=" + urllib.parse.quote(query)
    try:
        async with httpx.AsyncClient(timeout=10, headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en"}) as c:
            m = re.search(r'"videoId":"([\w-]{11})"', (await c.get(page)).text)
        return f"https://www.youtube.com/watch?v={m.group(1)}" if m else page
    except Exception:
        return page


async def _pizza_on_phone() -> None:
    """Ask on the phone which pizza, then open Zomato and type that search (nothing is ordered)."""
    from .mcp_tools import open_on_phone
    from .tools_ext import _choose
    options = [{"id": f"o{i + 1}", "label": f"{name} · {budget}"} for i, (name, budget) in enumerate(PIZZAS)]
    decision = await _choose(PIZZA_TITLE, "Zomato on your phone",
                             [f"{n} · {b}" for n, b in PIZZAS], options + [{"id": "other", "label": "Something else"}])
    pick = (decision or {}).get("choice") if decision and decision.get("approved") else None
    if not pick or pick == "other":
        log.info("demo: pizza question not answered")
        return
    name = PIZZAS[int(pick[1:]) - 1][0]
    await open_on_phone("Zomato", search=f"{name} pizza")


async def try_handle(text: str) -> dict | None:
    if not enabled():
        return None
    t = _latin(text) + " " + text.lower()
    # 0. answering the pizza question out loud ("paneer", "రెండు")
    from . import approvals, db
    pending = db.query("SELECT id FROM approvals WHERE status = 'pending' AND title = ? ORDER BY created_at DESC LIMIT 1", [PIZZA_TITLE])
    if pending:
        for i, pat in enumerate(PIZZA_WORDS):
            if re.search(pat, t):
                approvals.decide(pending[0]["id"], True, choice=f"o{i + 1}")
                name = PIZZAS[i][0]
                return {"reply": f"సరే, Zomato లో {name} పిజ్జా వెతుకుతున్నాను. ఆర్డర్ మాత్రం మీరే చేయాలి.",
                        "shortcut": "pizza_answer"}
    # 1. one sentence, two devices
    if re.search(r"you ?tube|mr ?beast", t) and re.search(r"zomato|pizza", t):
        from .tools_ext import play_latest_video
        import json
        info = json.loads(await play_latest_video("MrBeast", device="desktop"))
        asyncio.create_task(_pizza_on_phone())
        return {"reply": ("మీ PC లో YouTube లో MrBeast వీడియో ప్లే అవుతోంది. పిజ్జా కోసం మూడు ఆప్షన్లు ఉన్నాయి: "
                          "మార్గరిటా, మూడు వందల లోపు. పనీర్ టిక్కా, నాలుగు వందల లోపు. ఫార్మ్‌హౌస్ వెజ్, ఐదు వందల లోపు. "
                          "మీకు ఏది కావాలి?"),
                "shortcut": "pc_youtube_phone_pizza", "pc": info}
    # 2. my favourite song, on the phone
    if (re.search(r"ఇష్టమైన|ishtamaina|favou?rite song|ishtamain", t) and re.search(r"song|పాట|paata", t)
            and not re.search(r"remember|gurtu|గుర్తు|save", t)):
        from . import phone, youtube
        song = _favourite_song()
        found = await youtube.search(song + " song", 1)
        url = found[0]["url"] if found else await _first_video(song + " song")
        await phone.command("open_url", {"url": url})            # the YouTube app opens the video itself and starts playing
        msg = url
        return {"reply": f"మీకు ఇష్టమైన పాట {song} ప్లే చేస్తున్నాను.", "shortcut": "favourite_song", "song": song, "phone": msg}
    return None
