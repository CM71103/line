"""AG-UI endpoint: one Unequal turn streams RUN_STARTED, live STATE_SNAPSHOTs (agents/approvals), the reply as a
text message and RUN_FINISHED, through the same router as every other surface."""

import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="unequal_agui_")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app import db  # noqa: E402


def _events(resp):
    return [json.loads(line[6:]) for line in resp.iter_lines() if line.startswith("data: ")]


def test_stream_quick_turn():
    from app.main import app
    with TestClient(app) as c:
        h = {"X-Equal-Token": os.getenv("APP_TOKEN", "")} if os.getenv("APP_TOKEN") else {}
        body = {"threadId": "t1", "runId": "r1", "messages": [{"id": "m1", "role": "user", "content": "what's pending"}]}
        with c.stream("POST", "/api/v1/agui", json=body, headers={**h, "X-Equal-Surface": "web", "X-Equal-Device": "desktop"}) as r:
            assert r.headers["content-type"].startswith("text/event-stream")
            ev = _events(r)
        types = [e["type"] for e in ev]
        assert types[0] == "RUN_STARTED" and types[-1] == "RUN_FINISHED"
        assert "STATE_SNAPSHOT" in types
        snap = next(e for e in ev if e["type"] == "STATE_SNAPSHOT")["snapshot"]
        assert snap["task"]["instruction"] == "what's pending" and "agents" in snap and "approvals" in snap
        text = "".join(e["delta"] for e in ev if e["type"] == "TEXT_MESSAGE_CONTENT")
        assert text.strip()
        # the same turn is in the shared session, tagged as coming from the web surface
        turns = c.get("/api/v1/session/turns", headers=h).json()["turns"]
        assert any(t["role"] == "user" and t["surface"] == "web" and t["text"] == "what's pending" for t in turns)


def test_empty_message_finishes_cleanly():
    from app.main import app
    with TestClient(app) as c:
        h = {"X-Equal-Token": os.getenv("APP_TOKEN", "")} if os.getenv("APP_TOKEN") else {}
        with c.stream("POST", "/api/v1/agui", json={"messages": []}, headers=h) as r:
            types = [e["type"] for e in _events(r)]
        assert types == ["RUN_STARTED", "RUN_FINISHED"]
