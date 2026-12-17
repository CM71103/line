"""Instant commands: no model, about 50 ms (idea taken from Freefall's fast path).

"scroll down", "a little more", "next tab", "go back", "zoom in", "pause", "again" act on the
window in front (never the Line bar). Only a whole sentence that is one of these matches; anything
longer falls through to the normal router, so "scroll a bit and open the first video" still goes
to the agent. Closing tabs or windows is deliberately not here: that stays with the agent.
"""
from __future__ import annotations

import asyncio
import ctypes
import logging
import re
import sys
import time

log = logging.getLogger("line.instant")

if sys.platform == "win32":
    _u = ctypes.WinDLL("user32", use_last_error=True)
    _dwm = ctypes.WinDLL("dwmapi")

_SKIP_TITLES = {"line", "program manager", "windows input experience", "task switching", "start", "search",
                "notification center", "action center", "system tray overflow window."}

# vk codes used here
VK = {"ctrl": 0x11, "shift": 0x10, "alt": 0x12, "tab": 0x09, "t": 0x54, "left": 0x25, "right": 0x27,
      "f5": 0x74, "plus": 0xBB, "minus": 0xBD, "zero": 0x30, "k": 0x4B, "m": 0x4D, "space": 0x20,
      "home": 0x24, "end": 0x23, "f": 0x46}

# phrase -> (label shown in the bar, action)
_FILL = r"(?:please |can you |could you |just |now |ok |okay |and |then )*"
_RULES: list[tuple[str, str, tuple]] = [
    (r"scroll (?:down )?(?:a (?:little|bit|little bit)|slightly|a touch)", "Scrolling a little", ("wheel", -3)),
    (r"scroll (?:up )?(?:a (?:little|bit|little bit)|slightly) up|scroll up a (?:little|bit)", "Scrolling up a little", ("wheel", 3)),
    (r"scroll(?: it)? down|go down|page down|down", "Scrolling down", ("wheel", -8)),
    (r"scroll(?: it)? up|go up|page up|up", "Scrolling up", ("wheel", 8)),
    (r"(?:scroll |go )?(?:to the )?(?:very )?top", "Back to the top", ("keys", ("ctrl", "home"))),
    (r"(?:scroll |go )?(?:to the )?(?:very )?bottom", "To the bottom", ("keys", ("ctrl", "end"))),
    (r"(?:go to (?:the )?)?next tab|switch tabs?", "Next tab", ("keys", ("ctrl", "tab"))),
    (r"(?:go to (?:the )?)?(?:previous|last) tab", "Previous tab", ("keys", ("ctrl", "shift", "tab"))),
    (r"(?:open (?:a )?)?new tab", "New tab", ("keys", ("ctrl", "t"))),
    (r"go back|back", "Going back", ("keys", ("alt", "left"))),
    (r"go forward|forward", "Going forward", ("keys", ("alt", "right"))),
    (r"refresh(?: (?:the|this) page)?|reload(?: (?:the|this) page)?", "Refreshing", ("keys", ("f5",))),
    (r"zoom in", "Zooming in", ("keys", ("ctrl", "plus"))),
    (r"zoom out", "Zooming out", ("keys", ("ctrl", "minus"))),
    (r"reset (?:the )?zoom", "Resetting zoom", ("keys", ("ctrl", "zero"))),
    (r"(?:pause|play|resume)(?: (?:the|this|it))?(?: video)?", "Play / pause", ("video", "k")),
    (r"mute(?: (?:it|the video))?|unmute(?: (?:it|the video))?", "Mute", ("video", "m")),
    (r"full ?screen", "Full screen", ("video", "f")),
]
_MORE = re.compile(r"^(?:again|once more|one more time|(?:a )?(?:little|bit|lil) more|more|keep (?:going|scrolling)|a bit more|do it again)$")
_last: dict = {"action": None, "at": 0.0, "label": ""}


def _norm(text: str) -> str:
    t = (text or "").lower().strip()
    t = re.sub(r"[.!?,]+", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"^(?:hey |hi |ok |okay )?line\b ?", "", t)
    t = re.sub(r"^" + _FILL, "", t)
    t = re.sub(r" (?:please|now|for me)$", "", t)
    return t.strip()


def match(text: str) -> tuple[str, tuple] | None:
    """(label, action) when the whole sentence is an instant command, else None."""
    t = _norm(text)
    if not t or len(t) > 40:
        return None
    if _MORE.match(t):
        if _last["action"] and time.monotonic() - _last["at"] < 20:
            return _last["label"], _last["action"]
        return None
    for pat, label, action in _RULES:
        if re.fullmatch(pat, t):
            return label, action
    return None


def _tool_window(hwnd: int) -> bool:
    ex = _u.GetWindowLongW(hwnd, -20)
    if ex & 0x80:            # WS_EX_TOOLWINDOW
        return True
    cloaked = ctypes.c_int(0)
    _dwm.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
    return bool(cloaked.value)


def target_window() -> tuple[int, str]:
    """The front-most real app window that is not Line's own bar."""
    from .windows_layout import visible_windows
    for hwnd, title in visible_windows():
        if title.strip().lower() in _SKIP_TITLES or _tool_window(hwnd):
            continue
        return hwnd, title
    return 0, ""


def _keys(*names: str) -> None:
    from .win_input import _send, KEYEVENTF_KEYUP
    codes = [VK[n] for n in names]
    _send([(c, 0, 0) for c in codes] + [(c, 0, KEYEVENTF_KEYUP) for c in reversed(codes)])


def _wheel(hwnd: int, notches: int) -> None:
    """Move the real pointer to the window's centre (so you can see it) and turn the wheel."""
    rect = (ctypes.c_long * 4)()
    _u.GetWindowRect(hwnd, ctypes.byref(rect))
    cx, cy = (rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2
    _u.SetCursorPos(cx, cy)
    step = 1 if notches > 0 else -1
    for _ in range(abs(notches)):
        _u.mouse_event(0x0800, 0, 0, 120 * step, 0)
        time.sleep(0.03)


def run(action: tuple, hwnd: int, title: str) -> bool:
    from .win_input import focus
    focus(hwnd)
    time.sleep(0.08)
    kind, arg = action
    if kind == "wheel":
        _wheel(hwnd, arg)
    elif kind == "keys":
        _keys(*arg)
    elif kind == "video":
        if "youtube" in title.lower():
            _keys(arg)
        elif arg == "k":
            _keys("space")          # most players pause on space
        else:
            return False            # mute / full screen keys only mean that on YouTube
    return True


_ORD = {"first": 1, "1st": 1, "top": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3, "fourth": 4, "4th": 4, "fifth": 5, "5th": 5}
_PICK = re.compile(r"^(?:open|play|click(?: on)?|start|watch)\s+(?:the\s+)?(first|1st|top|second|2nd|third|3rd|fourth|4th|fifth|5th)\s+"
                   r"(?:video|result|one)(?:\s+(?:here|on (?:the )?screen|on youtube))?$")


def _youtube_query(title: str) -> str:
    """'(12) Varun Mayya - YouTube - Brave' -> 'Varun Mayya'; '' for YouTube's home page or a video page."""
    t = re.sub(r"^\(\d+\)\s*", "", title or "")
    if " - YouTube" not in t:
        return ""
    q = t.split(" - YouTube")[0].strip()
    return "" if q.lower() in ("", "youtube") else q


async def _youtube_pick(text: str) -> str | None:
    """'open the first video' on a YouTube results page: the same top results Line's play_video uses, opened in that
    window. Windows-MCP cannot read Brave's page (it sees ~2 KB), so this needs no screen reading at all."""
    m = _PICK.match(_norm(text))
    if not m:
        return None
    hwnd, title = target_window()
    q = _youtube_query(title)
    if not hwnd or not q:
        return None
    n = _ORD[m.group(1)]
    which = {1: "the first", 2: "the second", 3: "the third", 4: "the fourth", 5: "the fifth"}[n]
    from . import screen_click, youtube
    from .chain import _step
    from .windows_layout import navigate
    done = _step("youtube_pick", {"which": which, "query": q})
    t0 = time.perf_counter()
    # "First" means what the user SEES (their YouTube is signed in and personalised): look at the screen and click it.
    try:
        what = await screen_click.click(hwnd, f"the thumbnail of {which} video in the list on this YouTube page "
                                              "(a normal video with a duration badge; not a Short, not an ad, not the channel's picture)")
    except Exception as e:  # noqa: BLE001
        log.warning("INSTANT youtube pick: looking failed: %s", e)
        what = None
    if what:
        done(True)
        log.info("INSTANT youtube pick %d for %r -> clicked %r in %d ms", n, q, what[:60], (time.perf_counter() - t0) * 1000)
        return f"Playing {which} video."
    results = await youtube.search(q, count=n)                    # could not see it: YouTube's own top results
    if len(results) < n:
        done(False)
        log.info("INSTANT youtube pick: no result %d for %r", n, q)
        return None
    pick = results[n - 1]
    ok = await asyncio.to_thread(navigate, hwnd, pick["url"])
    done(ok)
    log.info("INSTANT youtube pick %d for %r -> %s (%s) in %d ms", n, q, pick["title"][:60], pick["url"],
             (time.perf_counter() - t0) * 1000)
    return f"Playing {pick['title'][:70]}." if ok else None


_CLICK = re.compile(r"^(?:click|tap)(?: on)?(?:the |that |this )?(.{3,60})$")


async def _click_on(text: str) -> str | None:
    """'click on Art of Delegation', 'click the subscribe button': look at the window in front, click it."""
    m = _CLICK.match(_norm(text))
    if not m:
        return None
    hwnd, title = target_window()
    if not hwnd:
        return None
    from . import screen_click
    from .chain import _step
    target = re.sub(r"^(?:on\s+)?(?:the\s+)?", "", m.group(1).strip())
    done = _step("screen_click", {"target": target})
    t0 = time.perf_counter()
    try:
        what = await screen_click.click(hwnd, target)
    except Exception as e:  # noqa: BLE001
        log.warning("INSTANT click %r failed: %s", target, e)
        what = None
    done(bool(what))
    log.info("INSTANT click %r on %r -> %r in %d ms", target, title[:50], what, (time.perf_counter() - t0) * 1000)
    return f"Clicked {target}." if what else None


async def try_handle(text: str) -> str | None:
    if sys.platform != "win32":
        return None
    picked = await _youtube_pick(text) or await _click_on(text)
    if picked:
        return picked
    m = match(text)
    if not m:
        if len(text) < 40:
            log.info("INSTANT no match for %r (normalised %r)", text, _norm(text))
        return None
    label, action = m
    hwnd, title = target_window()
    if not hwnd:
        log.info("INSTANT %s skipped: no app window in front", label)
        return None
    from .chain import _step
    done = _step("instant_command", {"label": label, "window": title[:60]})
    t0 = time.perf_counter()
    try:
        ok = await asyncio.to_thread(run, action, hwnd, title)
    except Exception as e:  # noqa: BLE001
        log.warning("INSTANT %s FAILED on %r: %s", label, title[:60], e)
        done(False)
        return None
    done(ok)
    _last.update(action=action, at=time.monotonic(), label=label)
    log.info("INSTANT %s on %r in %d ms", label, title[:60], (time.perf_counter() - t0) * 1000)
    return f"{label}."
