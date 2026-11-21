"""The Line: Unequal as a thin floating bar at the top of the screen, over every app and the desktop.

Drag it sideways, click for the drop-down (updates, approvals), double-click to open the full app,
Ctrl+Space anywhere to start/stop a live voice call. Uses Windows' built-in Edge WebView2 (via pywebview) —
no Electron.

Run:  desktop/.venv/Scripts/python desktop/the_line.py      (backend must be running on :8080)
"""

from __future__ import annotations

import os
import threading
import webbrowser

import webview

BACKEND = os.getenv("UNEQUAL_URL", "http://127.0.0.1:8080").rstrip("/")
TOKEN = os.getenv("APP_TOKEN", "")
W, PILL_H, GAP, PANEL_H = 440, 46, 8, 330
H_COLLAPSED, H_OPEN = PILL_H, PILL_H + GAP + PANEL_H


def _shape(win: "webview.Window", expanded: bool) -> None:
    """Clip the window to the pill (and the drop-down panel) so nothing but the bar shows on screen."""
    try:
        import ctypes
        from ctypes import wintypes
        user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
        hwnd = int(win.native.Handle.ToInt64()) if hasattr(win.native, "Handle") else user32.FindWindowW(None, "Unequal")
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        s = (rect.right - rect.left) / W            # DPI scale (physical px per CSS px)
        w = rect.right - rect.left
        pill = gdi32.CreateRoundRectRgn(0, 0, w + 1, int(PILL_H * s) + 1, int(PILL_H * s), int(PILL_H * s))
        if expanded:
            top = int((PILL_H + GAP) * s)
            panel = gdi32.CreateRoundRectRgn(0, top, w + 1, top + int(PANEL_H * s) + 1, int(36 * s), int(36 * s))
            gdi32.CombineRgn(pill, pill, panel, 2)  # RGN_OR
        user32.SetWindowRgn(hwnd, pill, True)
    except Exception as e:
        print("shape:", e)


class LineApi:
    def __init__(self) -> None:
        self.win: webview.Window | None = None
        self.screen_w = 1920
        self.screen_h = 1080
        self.open = False

    def move_by(self, dx: float, dy: float = 0) -> None:
        """Free drag anywhere on screen, kept fully visible."""
        w = self.win
        if not w:
            return
        height = H_OPEN if self.open else H_COLLAPSED
        x = max(0, min(int(w.x + dx), self.screen_w - W))
        y = max(0, min(int(w.y + dy), self.screen_h - height))
        w.move(x, y)

    def expand(self, on: bool) -> None:
        if self.win:
            self.open = on
            if on and self.win.y + H_OPEN > self.screen_h:   # near the bottom: lift so the drop-down fits
                self.win.move(self.win.x, max(0, self.screen_h - H_OPEN))
            self.win.resize(W, H_OPEN if on else H_COLLAPSED)
            _shape(self.win, on)

    def open_app(self) -> None:
        webbrowser.open(f"{BACKEND}/app" + (f"?token={TOKEN}" if TOKEN else ""))


def _presence() -> None:
    """Tell Unequal the laptop is online (queued tasks for it get offered the moment this starts)."""
    import json
    import platform
    import time
    import urllib.request
    body = json.dumps({"device": "desktop", "name": platform.node() or "Laptop"}).encode()
    while True:
        try:
            req = urllib.request.Request(f"{BACKEND}/api/v1/devices/hello", data=body, method="POST",
                                         headers={"content-type": "application/json", **({"X-Equal-Token": TOKEN} if TOKEN else {})})
            urllib.request.urlopen(req, timeout=5).read()
        except Exception:
            pass
        time.sleep(20)


def _hotkey(win: webview.Window) -> None:
    try:
        import keyboard
        keyboard.add_hotkey("ctrl+space", lambda: win.evaluate_js("toggleCall()"))
    except Exception as e:  # global hotkeys may need extra rights on some systems; the mic button still works
        print("Ctrl+Space unavailable:", e)


def main() -> None:
    api = LineApi()
    try:
        api.screen_w, api.screen_h = webview.screens[0].width, webview.screens[0].height
    except Exception:
        pass
    url = f"{BACKEND}/overlay" + (f"?token={TOKEN}" if TOKEN else "")
    win = webview.create_window("Unequal", url, js_api=api, width=W, height=H_COLLAPSED,
                                x=(api.screen_w - W) // 2, y=4, frameless=True, on_top=True, transparent=True,
                                easy_drag=False, resizable=False, shadow=False, focus=False)
    api.win = win
    win.events.shown += lambda: _shape(win, False)

    def started() -> None:
        _shape(win, False)
        threading.Thread(target=_hotkey, args=(win,), daemon=True).start()
        threading.Thread(target=_presence, daemon=True).start()

    webview.start(started, gui="edgechromium")


if __name__ == "__main__":
    main()
