"""The 'hey Friday, play MrBeast's latest video, tell me the world news, summarize my last 5 mails' demo pieces."""
import asyncio
import json

from app import tools_ext, youtube
from app.textutil import strip_address


def test_strip_address():
    assert strip_address("Hey Friday, play MrBeast's latest video") == "play MrBeast's latest video"
    assert strip_address("okay unequal what's up") == "what's up"
    assert strip_address("Hey Friday") == "Hey Friday"
    assert strip_address("my friday plans") == "my friday plans"


def test_same_name():
    assert youtube.same_name("MrBeast", "MrBeast")
    assert youtube.same_name("Mr Beast", "MrBeast")
    assert not youtube.same_name("this-channel-does-not-exist-xyz", "Croom XYZ")


def test_play_latest_video_opens_desktop_link(monkeypatch):
    async def fake_latest(name, count=1):
        return {"channel": "MrBeast", "videos": [{"title": "T", "url": "https://www.youtube.com/watch?v=abcdefghijk", "published": "2026-11-20"}]}
    opened = []
    monkeypatch.setattr(youtube, "latest", fake_latest)
    monkeypatch.setattr("webbrowser.open", lambda u: opened.append(u) or True)
    out = json.loads(asyncio.run(tools_ext.play_latest_video("MrBeast", device="desktop")))
    assert out["status"] == "playing" and opened == ["https://www.youtube.com/watch?v=abcdefghijk"]


def test_play_latest_video_reports_unknown_channel(monkeypatch):
    async def fake_latest(name, count=1):
        return {"error": "nope"}
    monkeypatch.setattr(youtube, "latest", fake_latest)
    assert json.loads(asyncio.run(tools_ext.play_latest_video("zzz"))) == {"error": "nope"}
