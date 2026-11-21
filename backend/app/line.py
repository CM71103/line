"""Visibility and launch state for the local Windows floating bar."""

import os
import subprocess
import time

from . import db
from .config import REPO_DIR

DESKTOP = REPO_DIR / "desktop"
SCRIPT = DESKTOP / "the_line.py"
PYTHON = DESKTOP / ".venv" / "Scripts" / "python.exe"
_last_seen = None
_launch = None


def available() -> bool:
    return os.name == "nt" and SCRIPT.is_file() and PYTHON.is_file()


def visible() -> bool:
    setting = db.get("app_settings", "key", "line_visible")
    return setting is None or setting["value"] == "1"


def heartbeat() -> bool:
    global _last_seen
    _last_seen = time.monotonic()
    return visible()


def running() -> bool:
    return ((_last_seen is not None and time.monotonic() - _last_seen <= 5)
            or (_launch is not None and _launch.poll() is None))


def set_visible(show: bool, *, launch_local: bool = True) -> None:
    global _launch
    if show and launch_local and not running():
        _launch = subprocess.Popen(
            [str(PYTHON), str(SCRIPT)], cwd=DESKTOP,
            creationflags=subprocess.CREATE_NO_WINDOW,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    db.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES (?, ?)", ["line_visible", "1" if show else "0"])
