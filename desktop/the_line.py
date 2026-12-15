"""Line bar: Line as a thin floating bar in the top-right corner of the screen, over every app and the desktop.
It stays on top while you work, and keeps running in the background when you hide it from the app.

Drag it to move, use the keyboard button to type, or press Ctrl+Space to mute and unmute.
Uses Windows' built-in Edge WebView2 (via pywebview) —
no Electron.

Run:  desktop/.venv/Scripts/python desktop/the_line.py      (backend must be running on :8080)
"""

from __future__ import annotations

import os
import pathlib
import json
import threading
import time
import urllib.request
import webbrowser
from urllib.parse import urlsplit

import webview

BACKEND = os.getenv("LINE_URL", f"http://127.0.0.1:{os.getenv('PORT', '8080')}").rstrip("/")
TOKEN = os.getenv("APP_TOKEN", "")
HEADERS = {"X-Equal-Token": TOKEN} if TOKEN else {}
W, PILL_H = 440, 46
H_COLLAPSED, H_MAX = PILL_H, 470
RADIUS = 12                      # corner radius in CSS px; overlay.html uses the same value
RIGHT_GAP, TOP_GAP = 16, 12      # the bar opens in the top-right corner, clear of the screen edge


def _shape(win: "webview.Window", sections: list[tuple[int, int]]) -> None:
    """Clip the window to the pill (and the drop-down panel) so nothing but the bar shows on screen."""
    try:
        import ctypes
        from ctypes import wintypes
        user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
        hwnd = int(win.native.Handle.ToInt64()) if hasattr(win.native, "Handle") else user32.FindWindowW(None, "Line")
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        s = (rect.right - rect.left) / W            # DPI scale (physical px per CSS px)
        w = rect.right - rect.left
        R = int(2 * RADIUS * s)                                            # same corner radius as the page's CSS
        pill = gdi32.CreateRoundRectRgn(0, 0, w + 1, int(PILL_H * s) + 1, R, R)
        for top, bottom in sections:
            panel = gdi32.CreateRoundRectRgn(0, int(top * s), w + 1, int(bottom * s) + 1, R, R)
            gdi32.CombineRgn(pill, pill, panel, 2)  # RGN_OR
            gdi32.DeleteObject(panel)
        if not user32.SetWindowRgn(hwnd, pill, True):
            gdi32.DeleteObject(pill)
    except Exception as e:
        print("shape:", e)


DESKTOP_DIR = pathlib.Path(__file__).resolve().parent


def _keep_on_top(win: "webview.Window") -> None:
    """Re-assert always-on-top. Windows can drop it after a hide/show or when other apps raise themselves, which left
    the bar under the user's windows; this runs every second and costs nothing when the flag is still set."""
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        try:
            hwnd = int(win.native.Handle.ToInt64())
        except Exception:                                   # not on the UI thread, or another GUI backend
            hwnd = user32.FindWindowW(None, "Line")
        if hwnd and user32.IsWindowVisible(hwnd) and not (user32.GetWindowLongW(hwnd, -20) & 0x8):     # WS_EX_TOPMOST
            user32.SetWindowPos(wintypes.HWND(hwnd), wintypes.HWND(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)    # HWND_TOPMOST, NOSIZE|NOMOVE|NOACTIVATE
    except Exception:
        pass


# Line has two looks, the user's choice (You > Line on desktop, or PUT /api/v1/line {"style": ...}):
#   "bar"   the notification bar in the top-right corner (the default);
#   "round" a small circle in that corner, above every window; click it and it opens into the bar, close the bar and it
#           goes back to the circle. Drag the circle to move it. Both live in this one app.
HEAD_D = 62
HEAD_HTML = """<!doctype html><html><head><meta charset="utf-8"><style>
html,body{margin:0;width:100%;height:100%;background:#fff;overflow:hidden;user-select:none;cursor:pointer}
#b{position:absolute;left:0;top:0;width:__D__px;height:__D__px;border-radius:50%;background:#fff;overflow:hidden;display:flex;align-items:center;justify-content:center;box-shadow:inset 0 0 9px rgba(140,130,255,.55)}#b::before{content:'';position:absolute;inset:-30%;background:conic-gradient(#7AA2FF,#B98CFF,#FF9EC4,#FFC98A,#8EE3D0,#7AA2FF);animation:spin 5s linear infinite;filter:blur(3px)}#b::after{content:'';position:absolute;inset:4px;border-radius:50%;background:#fff;box-shadow:0 0 6px 2px rgba(255,255,255,.9)}#b svg{position:relative;z-index:1;width:72%;height:72%}#b.on::before{animation-duration:1.6s}@keyframes spin{to{transform:rotate(360deg)}}
</style></head><body><div id="b" title="Line: click to open, drag to move">__SVG__</div><script>
let down=null, moved=false;
addEventListener('pointerdown',e=>{down={x:e.screenX,y:e.screenY};moved=false;document.body.setPointerCapture(e.pointerId)});
addEventListener('pointermove',e=>{if(!down)return;const dx=e.screenX-down.x,dy=e.screenY-down.y;
  if(!moved&&Math.hypot(dx,dy)<4)return;moved=true;down={x:e.screenX,y:e.screenY};pywebview.api.head_move(dx,dy)});
addEventListener('pointerup',e=>{if(down&&!moved)pywebview.api.head_click();down=null});
window.setOn=v=>document.getElementById('b').classList.toggle('on',!!v);
</script></body></html>"""


def _round(title: str, d: int) -> None:
    """Clip a window to a circle."""
    try:
        import ctypes
        from ctypes import wintypes
        user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
        hwnd = user32.FindWindowW(None, title)
        if not hwnd:
            return
        dpi = user32.GetDpiForWindow(wintypes.HWND(hwnd)) or 96
        px = round(d * dpi / 96)
        rgn = gdi32.CreateEllipticRgn(0, 0, px + 1, px + 1)
        user32.SetWindowRgn(wintypes.HWND(hwnd), wintypes.HANDLE(rgn), True)
    except Exception:
        pass


def _topmost(title: str) -> None:
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        hwnd = user32.FindWindowW(None, title)
        if hwnd and user32.IsWindowVisible(hwnd) and not (user32.GetWindowLongW(hwnd, -20) & 0x8):
            user32.SetWindowPos(wintypes.HWND(hwnd), wintypes.HWND(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
    except Exception:
        pass


class LineApi:
    def __init__(self) -> None:
        self.win: webview.Window | None = None
        self.screen_w = 1920
        self.screen_h = 1080
        self.sections: list[tuple[int, int]] = []
        self.visible = True
        self.head: webview.Window | None = None
        self.style = "bar"
        self.head_shown = False

    def move_by(self, dx: float, dy: float = 0) -> None:
        """Free drag anywhere on screen, kept fully visible."""
        w = self.win
        if not w:
            return
        height = self.sections[-1][1] if self.sections else H_COLLAPSED
        x = max(0, min(int(w.x + dx), self.screen_w - W))
        y = max(0, min(int(w.y + dy), self.screen_h - height))
        w.move(x, y)

    def resize_sections(self, sections: list[list[int]]) -> None:
        measured = [(top, bottom) for top, bottom in sections if PILL_H <= top < bottom <= H_MAX]
        if not self.win or measured == self.sections:
            return
        self.sections = measured
        height = measured[-1][1] if measured else H_COLLAPSED
        if self.win.y + height > self.screen_h:
            self.win.move(self.win.x, max(0, self.screen_h - height))
        self.win.resize(W, height)
        _shape(self.win, measured)

    def open_link(self, url: str) -> bool:
        link = urlsplit(url)
        if link.scheme not in {"http", "https"} or not link.hostname or link.username or link.password:
            return False
        return webbrowser.open(url, new=2)

    def head_move(self, dx: float, dy: float) -> None:
        h = self.head
        if h:
            h.move(max(0, min(int(h.x + dx), self.screen_w - HEAD_D)), max(0, min(int(h.y + dy), self.screen_h - HEAD_D)))

    def _apply_head(self) -> None:
        """The circle shows only in the round look, and only while the bar is closed."""
        want = self.style == "round" and not self.visible
        if not self.head or want == self.head_shown:
            return
        if want:
            self.head.show()
            _round("Line head", HEAD_D)
        else:
            self.head.hide()
        self.head_shown = want

    def set_style(self, style: str) -> None:
        if style == self.style:
            return
        self.style = style
        if style == "round" and self.visible:          # switching to the circle: fold the bar into it
            self.head_click(show=False)
        self._apply_head()

    def head_click(self, show: bool = True) -> None:
        """Open the bar from the circle (or fold it back), and tell Line so every surface agrees."""
        self._sync_visibility(show)
        try:
            req = urllib.request.Request(f"{BACKEND}/api/v1/line", data=json.dumps({"visible": show}).encode(), method="PUT",
                                         headers={"content-type": "application/json", **HEADERS})
            urllib.request.urlopen(req, timeout=3).read()
        except OSError:
            pass

    def _sync_visibility(self, visible: bool) -> None:
        if not self.win or self.visible == visible:
            return
        if visible:
            self.win.show()
            _shape(self.win, self.sections)
            self.win.run_js("void window.resumeLine?.()")
        else:
            try:
                self.win.run_js("void window.pauseLine?.()")
            finally:
                self.win.hide()
        self.visible = visible
        self._apply_head()


def _follow_visibility(api: LineApi) -> None:
    while True:
        try:
            request = urllib.request.Request(f"{BACKEND}/api/v1/line/heartbeat", method="POST", headers=HEADERS)
            with urllib.request.urlopen(request, timeout=3) as response:
                body = json.load(response)
            visible = body["visible"]
            for command in body.get("commands") or []:          # the server asks this PC to do something (open a link)
                if command.get("cmd") == "open_url":
                    api.open_link(str(command.get("url") or ""))
            api._sync_visibility(visible)
            api.set_style(body.get("style") or "bar")
        except (OSError, ValueError, KeyError):
            pass
        if api.win and api.visible:
            _keep_on_top(api.win)
        if api.head_shown:
            _topmost("Line head")
        time.sleep(1)


def _presence() -> None:
    """Tell Line the laptop is online (queued tasks for it get offered the moment this starts)."""
    import platform
    body = json.dumps({"device": "desktop", "name": platform.node() or "Laptop"}).encode()
    while True:
        try:
            req = urllib.request.Request(f"{BACKEND}/api/v1/devices/hello", data=body, method="POST",
                                         headers={"content-type": "application/json", **HEADERS})
            urllib.request.urlopen(req, timeout=5).read()
        except Exception:
            pass
        time.sleep(20)


def _hotkey(api: LineApi) -> None:
    try:
        import keyboard
        def toggle() -> None:
            if api.win and api.visible:
                api.win.run_js("void window.toggleCall?.()")
        keyboard.add_hotkey("ctrl+space", toggle)
    except Exception as e:  # global hotkeys may need extra rights on some systems; the mic button still works
        print("Ctrl+Space unavailable:", e)


def _single_instance() -> bool:
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    kernel.CreateMutexW.restype = wintypes.HANDLE
    handle = kernel.CreateMutexW(None, False, "Local\\LineTheLine")
    return bool(handle) and ctypes.get_last_error() != 183  # ERROR_ALREADY_EXISTS


def main() -> None:
    if not _single_instance():
        return
    api = LineApi()
    try:
        api.screen_w, api.screen_h = webview.screens[0].width, webview.screens[0].height
    except Exception:
        pass
    url = f"{BACKEND}/overlay?v={int(time.time())}" + (f"&token={TOKEN}" if TOKEN else "")      # fresh each start: no stale bar
    win = webview.create_window("Line", url, width=W, height=H_COLLAPSED,
                                x=max(0, api.screen_w - W - RIGHT_GAP), y=TOP_GAP, frameless=True,   # top-right corner
                                on_top=True, transparent=False, background_color="#FFFFFF",   # shape = SetWindowRgn, never a black backdrop
                                easy_drag=False, resizable=False, shadow=False, focus=True, min_size=(W, H_COLLAPSED))
    api.win = win
    win.expose(api.move_by, api.resize_sections, api.open_link)
    win.events.shown += lambda: _shape(win, api.sections)
    svg = (DESKTOP_DIR / "assets" / "line.svg").read_text(encoding="utf-8") if (DESKTOP_DIR / "assets" / "line.svg").exists() else "Line"
    head = webview.create_window("Line head", html=HEAD_HTML.replace("__SVG__", svg).replace("__D__", str(HEAD_D)), width=HEAD_D, height=HEAD_D,
                                 x=api.screen_w - HEAD_D - RIGHT_GAP, y=TOP_GAP,      # the bar's own corner
                                 frameless=True, hidden=True, on_top=True, resizable=False, shadow=False, focus=False,
                                 background_color="#FFFFFF", min_size=(HEAD_D, HEAD_D))
    api.head = head
    head.expose(api.head_move, api.head_click)

    def started() -> None:
        _shape(win, api.sections)
        threading.Thread(target=_hotkey, args=(api,), daemon=True).start()
        threading.Thread(target=_presence, daemon=True).start()
        threading.Thread(target=_follow_visibility, args=(api,), daemon=True).start()

    webview.start(started, gui="edgechromium")


if __name__ == "__main__":
    main()
