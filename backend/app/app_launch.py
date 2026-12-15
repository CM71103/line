"""Open any installed Windows app by name, fast and without a model: "open Premiere Pro", "open camera", "launch calendar".

Windows lists every Start-menu app (classic programs and Store apps such as Camera, Calendar, Clock) with Get-StartApps.
That takes about 2 s, so the list is read once in the background at startup and cached; opening is then
`explorer shell:AppsFolder\\<AppID>`, the same thing the Start menu does (well under a second).
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import threading
import time

_apps: list[dict] = []
_loaded_at = 0.0
_lock = threading.Lock()

ALIASES = {                       # spoken name -> words in the Start-menu name
    "premiere": "premiere pro", "pr": "premiere pro", "photoshop": "photoshop", "ps": "photoshop",
    "after effects": "after effects", "ae": "after effects", "word": "word", "excel": "excel",
    "powerpoint": "powerpoint", "ppt": "powerpoint", "vs code": "visual studio code", "vscode": "visual studio code",
    "code": "visual studio code", "explorer": "file explorer", "files": "file explorer", "my files": "file explorer",
    "file manager": "file explorer", "alarm": "clock", "alarms": "clock", "timer": "clock", "webcam": "camera",
    "settings": "settings", "control panel": "control panel", "terminal": "terminal", "cmd": "command prompt",
    "calculator": "calculator", "calc": "calculator", "store": "microsoft store", "photos": "photos", "gallery": "photos",
    "mail": "mail", "outlook": "outlook", "teams": "teams", "task manager": "task manager", "snipping tool": "snipping tool",
}
FOLDERS = {"downloads": "Downloads", "documents": "Documents", "desktop": "Desktop", "pictures": "Pictures",
           "videos": "Videos", "music": "Music"}
_OPEN = re.compile(r"^\s*(?:hey\s+line[,\s]+)?(?:please\s+|can you\s+|could you\s+)?(?:open|launch|start|run|bring up)\s+"
                   r"(?:up\s+)?(?:the\s+|my\s+|a\s+)?(.+?)(?:\s+(?:app|application|program|folder))?"
                   r"(?:\s+(?:on|in)\s+(?:my\s+|the\s+)?(?:pc|laptop|computer|desktop|windows))?\s*(?:please)?[.!]?\s*$", re.I)
_NOT_AN_APP = re.compile(r"\b(?:and|then|search|play|video|song|tab|browsers?|windows|side by side|website|site|link|"
                         r"phone|mobile|\.com|https?|youtube|gmail|maps)\b", re.I)


def available() -> bool:
    return sys.platform == "win32"


def _load() -> None:
    global _apps, _loaded_at
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command",
                              "Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress"],
                             capture_output=True, text=True, timeout=30, creationflags=subprocess.CREATE_NO_WINDOW)
        rows = json.loads(out.stdout or "[]")
        rows = rows if isinstance(rows, list) else [rows]
        with _lock:
            _apps = [{"name": r["Name"], "id": r["AppID"]} for r in rows if r.get("Name") and r.get("AppID")]
            _loaded_at = time.time()
    except Exception:
        pass


def warm() -> None:
    """Read the app list in the background (called at startup)."""
    if available():
        threading.Thread(target=_load, name="start-apps", daemon=True).start()


def _norm(s: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9+ ]", " ", s.lower()).split())


def find(name: str) -> dict | None:
    """The best Start-menu match for a spoken app name, or None."""
    if not _apps or time.time() - _loaded_at > 3600:
        _load()
    q = _norm(name)
    q = ALIASES.get(q, q)
    words = q.split()
    if not words:
        return None
    best, best_score = None, 0.0
    for app in _apps:
        n = _norm(app["name"])
        nw = n.split()
        if n == q:
            score = 100.0
        elif all(w in nw for w in words):
            score = 50.0 - len(nw) + (5 if nw[: len(words)] == words else 0)
        elif len(q) >= 4 and n.startswith(q):
            score = 30.0 - len(nw)
        else:
            continue
        if any(bad in n for bad in ("uninstall", "readme", "help", "documentation", "release notes")):
            score -= 40
        if score > best_score:
            best, best_score = app, score
    return best if best_score > 0 else None


def parse(text: str) -> str | None:
    m = _OPEN.match(text)
    if not m or _NOT_AN_APP.search(m.group(1)):
        return None
    name = m.group(1).strip()
    return name if 0 < len(name) <= 40 else None


def open_app(name: str) -> dict:
    """Open an installed app (or a known folder) by name."""
    import os
    key = _norm(name)
    if key in FOLDERS or key.removesuffix(" folder") in FOLDERS:
        path = os.path.join(os.path.expanduser("~"), FOLDERS[key.removesuffix(" folder")])
        os.startfile(path)
        return {"status": "opened", "app": FOLDERS[key.removesuffix(" folder")] + " folder"}
    app = find(name)
    if not app:
        return {"status": "not_found", "error": f"I couldn't find an app called {name} on this PC."}
    subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{app['id']}"], creationflags=subprocess.CREATE_NO_WINDOW)
    return {"status": "opened", "app": app["name"]}


async def try_handle(text: str, device: str) -> str | None:
    """Spoken reply when the request is "open <an installed app>", else None (the agent takes it)."""
    if not available():
        return None
    from . import devices
    if devices.target() == "phone" or (device == "phone" and devices.target() != "desktop"):
        return None
    name = parse(text)
    if not name:
        return None
    import asyncio
    key = _norm(name)
    if key not in FOLDERS and key.removesuffix(" folder") not in FOLDERS and not await asyncio.to_thread(find, name):
        return None
    out = await asyncio.to_thread(open_app, name)
    return f"Opening {out['app']}." if out["status"] == "opened" else None
