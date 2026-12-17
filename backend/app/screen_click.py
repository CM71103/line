"""Look once, click once (Windows).

A screenshot of the window in front, one vision call to the quick model ("where is the first video?"), then the real
pointer glides there and clicks, so the viewer sees it move. About 2-3 s, where Windows-MCP spent 20 s+ reading the
screen and still could not see inside Brave's page (it gets ~2 KB of it).
"""
from __future__ import annotations

import asyncio
import base64
import ctypes
import io
import json
import logging
import re
import sys
import time

log = logging.getLogger("line.screen_click")

if sys.platform == "win32":
    _u = ctypes.WinDLL("user32", use_last_error=True)
    _u.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
    _u.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]

_PER_MONITOR_V2 = ctypes.c_void_p(-4)


class _Physical:
    """Inside this block the thread works in real screen pixels (the laptop runs at 125% scaling)."""
    def __enter__(self):
        self.old = _u.SetThreadDpiAwarenessContext(_PER_MONITOR_V2)
    def __exit__(self, *exc):
        _u.SetThreadDpiAwarenessContext(ctypes.c_void_p(self.old))


def _grab(hwnd: int):
    from PIL import ImageGrab
    with _Physical():
        r = (ctypes.c_long * 4)()
        _u.GetWindowRect(hwnd, ctypes.byref(r))
        img = ImageGrab.grab(bbox=(r[0], r[1], r[2], r[3]), all_screens=True)
    return img, (r[0], r[1])


def _glide_click(x: int, y: int, dur: float = 0.45) -> None:
    with _Physical():
        p = (ctypes.c_long * 2)()
        _u.GetCursorPos(ctypes.byref(p))
        sx, sy, n = p[0], p[1], 24
        for i in range(1, n + 1):
            t = i / n
            e = t * t * (3 - 2 * t)
            _u.SetCursorPos(int(sx + (x - sx) * e), int(sy + (y - sy) * e))
            time.sleep(dur / n)
        time.sleep(0.08)
        _u.mouse_event(0x0002, 0, 0, 0, 0)
        time.sleep(0.05)
        _u.mouse_event(0x0004, 0, 0, 0, 0)


async def locate(hwnd: int, target: str) -> tuple[int, int, str] | None:
    """Screen position (physical pixels) of `target` in the window, or None when the model cannot see it."""
    from .agent import _provider
    p = _provider()
    if p is None:
        return None
    t0 = time.perf_counter()
    img, (ox, oy) = await asyncio.to_thread(_grab, hwnd)
    scale = img.width / 1100 if img.width > 1100 else 1.0     # smaller image, quicker answer; still enough to find a thumbnail
    small = img.resize((round(img.width / scale), round(img.height / scale))) if scale > 1 else img
    buf = io.BytesIO()
    small.convert("RGB").save(buf, "JPEG", quality=82)
    b64 = base64.b64encode(buf.getvalue()).decode()
    prompt = (f"This screenshot ({small.width}x{small.height} pixels) is the window the user is looking at. Find: {target}. "
              'Reply with JSON only, on one line: {"x": <int>, "y": <int>, "what": "<at most 6 words>"} giving the '
              'pixel centre of the thing to click. If it is not visible, reply {"x": null}.')
    resp = await p._get().chat.completions.create(
        model=p._fast, max_completion_tokens=300,
        messages=[{"role": "user", "content": [{"type": "text", "text": prompt},
                                               {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}}]}])
    raw = (resp.choices[0].message.content or "").strip()
    m = re.search(r"\{.*\}", raw, re.S)
    try:
        d = json.loads(m.group(0)) if m else {}
    except ValueError:
        d = {}
    if not isinstance(d.get("x"), (int, float)) or not isinstance(d.get("y"), (int, float)):
        log.info("LOOK %r: not found in %.2f s (%s)", target[:60], time.perf_counter() - t0, raw[:120])
        return None
    x, y = ox + round(d["x"] * scale), oy + round(d["y"] * scale)
    log.info("LOOK %r -> (%d, %d) %r in %.2f s via %s", target[:60], x, y, str(d.get("what", ""))[:60],
             time.perf_counter() - t0, p._fast)
    return x, y, str(d.get("what") or "")


async def click(hwnd: int, target: str) -> str | None:
    """Find `target` in the window and click it with the real pointer. Returns what was clicked, or None."""
    from .win_input import focus
    await asyncio.to_thread(focus, hwnd)
    await asyncio.sleep(0.15)
    spot = await locate(hwnd, target)
    if not spot:
        return None
    x, y, what = spot
    await asyncio.to_thread(_glide_click, x, y)
    return what or target
