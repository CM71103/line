"""Desktop on your phone: live MJPEG stream of the laptop screen, plus optional tap-to-control.

Viewing requires the device token. Control (mouse/keyboard from the phone) is OFF unless DESKTOP_CONTROL=1, and every
control event is written to the audit log."""

from __future__ import annotations

import asyncio
import io
import logging
import time

from .config import settings
from .events import bus

log = logging.getLogger("equal.desktop")


def _grab_jpeg(monitor: int, max_w: int, quality: int) -> tuple[bytes, int, int]:
    import mss
    from PIL import Image

    with mss.mss() as sct:
        mons = sct.monitors
        mon = mons[monitor] if 0 < monitor < len(mons) else mons[1]
        shot = sct.grab(mon)
        img = Image.frombytes("RGB", shot.size, shot.rgb)
    w, h = img.size
    if w > max_w:
        img = img.resize((max_w, int(h * max_w / w)))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality, optimize=True)
    return buf.getvalue(), w, h


async def frames(fps: float = 4.0, monitor: int = 1, max_w: int = 1280, quality: int = 60):
    """Yields multipart MJPEG chunks forever (browsers and Android WebView render this natively)."""
    period = 1.0 / max(0.5, min(fps, 12.0))
    while True:
        t0 = time.monotonic()
        try:
            jpg, _, _ = await asyncio.to_thread(_grab_jpeg, monitor, max_w, quality)
        except Exception as e:
            log.warning("screen grab failed: %s", e)
            await asyncio.sleep(1)
            continue
        yield (b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(jpg)).encode() + b"\r\n\r\n"
               + jpg + b"\r\n")
        await asyncio.sleep(max(0.0, period - (time.monotonic() - t0)))


def screen_size(monitor: int = 1) -> tuple[int, int]:
    import mss
    with mss.mss() as sct:
        mons = sct.monitors
        mon = mons[monitor] if 0 < monitor < len(mons) else mons[1]
        return mon["width"], mon["height"]


def control(kind: str, x: float | None = None, y: float | None = None, text: str | None = None,
            key: str | None = None, monitor: int = 1) -> dict:
    """x, y are fractions (0..1) of the streamed image, so the phone doesn't need to know the real resolution."""
    if not settings.desktop_control:
        raise PermissionError("Desktop control is disabled (set DESKTOP_CONTROL=1 on the laptop to allow it).")
    import mss
    import pyautogui

    pyautogui.FAILSAFE = True
    with mss.mss() as sct:
        mon = sct.monitors[monitor] if 0 < monitor < len(sct.monitors) else sct.monitors[1]
    px = int(mon["left"] + (x or 0) * mon["width"]) if x is not None else None
    py = int(mon["top"] + (y or 0) * mon["height"]) if y is not None else None
    if kind == "click" and px is not None:
        pyautogui.click(px, py)
    elif kind == "double_click" and px is not None:
        pyautogui.doubleClick(px, py)
    elif kind == "scroll":
        pyautogui.scroll(int((y or 0) * -800))
    elif kind == "type" and text:
        pyautogui.write(text, interval=0.01)
    elif kind == "key" and key:
        pyautogui.press(key)
    else:
        raise ValueError(f"unsupported control {kind}")
    bus.publish("desktop.control", {"kind": kind, "x": px, "y": py, "text": (text or "")[:40], "key": key}, actor="user")
    return {"ok": True}


VIEWER_HTML = """<!doctype html><html><head><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1,maximum-scale=4">
<title>Desktop</title><style>
html,body{margin:0;background:#0e1116;color:#e8ebf0;font-family:system-ui,sans-serif;height:100%}
#wrap{display:flex;flex-direction:column;height:100%} #img{width:100%;height:auto;display:block;touch-action:manipulation}
#bar{display:flex;gap:6px;padding:8px;flex-wrap:wrap;align-items:center;font-size:13px}
button,input{background:#1f2530;color:#e8ebf0;border:1px solid #2a313d;border-radius:8px;padding:7px 10px;font-size:13px}
#mode{margin-left:auto;color:#8b94a5}
</style></head><body><div id=wrap>
<div id=bar><span>🖥 Your laptop · live</span><span id=mode></span></div>
<img id=img src="stream?token=__TOKEN__&fps=__FPS__">
<div id=bar2 style="display:__CTRL__;padding:8px;gap:6px;flex-wrap:wrap">
 <input id=t placeholder="type text" style="flex:1"><button onclick="send({kind:'type',text:t.value});t.value=''">Type</button>
 <button onclick="send({kind:'key',key:'enter'})">Enter</button><button onclick="send({kind:'key',key:'esc'})">Esc</button>
 <button onclick="send({kind:'scroll',y:0.5})">Scroll ↓</button><button onclick="send({kind:'scroll',y:-0.5})">Scroll ↑</button>
</div></div><script>
const ctrl = "__CTRL__" !== "none";
document.getElementById('mode').textContent = ctrl ? 'tap to click' : 'view only';
function send(b){fetch('control?token=__TOKEN__',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(b)})}
if (ctrl) document.getElementById('img').addEventListener('click', e => {
  const r = e.target.getBoundingClientRect();
  send({kind:'click', x:(e.clientX-r.left)/r.width, y:(e.clientY-r.top)/r.height});
});
</script></body></html>"""
