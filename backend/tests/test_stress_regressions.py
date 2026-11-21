import asyncio
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from types import SimpleNamespace

import httpx

from app import browser_use_runner, db, phone, sessions
from app.events import EventBus


def test_concurrent_first_turns_share_one_session(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "_conn", None)
    monkeypatch.setattr(db.settings, "db_path", tmp_path / "stress.sqlite")
    connection = db.conn()
    gate = Barrier(16)

    def send(index):
        gate.wait()
        device = "desktop" if index % 2 else "phone"
        return sessions.add_turn("user", f"Synthetic turn {index}", device)["session_id"]

    try:
        with ThreadPoolExecutor(max_workers=16) as pool:
            ids = set(pool.map(send, range(16)))
        assert len(ids) == 1
        session_id = ids.pop()
        assert len(sessions.transcript(session_id)) == 16
        assert set(db.get("sessions", "id", session_id)["devices"]) == {"desktop", "phone"}
    finally:
        connection.close()


def test_browser_uses_one_headless_chromium_and_reports_incomplete_jobs(monkeypatch):
    import browser_use

    browsers = []

    class Browser:
        def __init__(self, kind, *, headless, keep_alive, **kwargs):
            assert (kind, headless, keep_alive) == ("chromium", True, True)
            self.in_use = False
            self.stopped = False
            browsers.append(self)

        async def stop(self):
            self.stopped = True

    class Agent:
        def __init__(self, *, task, browser, **kwargs):
            self.task = task
            self.browser = browser

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            pass

        async def run(self, *, max_steps, timeout):
            assert not self.browser.in_use
            self.browser.in_use = True
            try:
                await asyncio.sleep(0)
                done = self.task.startswith("complete")
                return SimpleNamespace(is_done=lambda: done, success=None, status="max_steps",
                                       final_result=lambda: "Found it." if done else None, error=None)
            finally:
                self.browser.in_use = False

    monkeypatch.setattr(browser_use, "Browser", Browser)
    monkeypatch.setattr(browser_use, "Agent", Agent)
    monkeypatch.setattr(browser_use_runner, "_browsers", {})
    monkeypatch.setattr(browser_use_runner, "_browser_locks", {True: asyncio.Lock()})
    monkeypatch.setattr(browser_use_runner, "_make_llm", lambda: object())
    monkeypatch.setattr(browser_use_runner.settings, "browser_headless", True)

    async def exercise():
        results = await asyncio.gather(*(browser_use_runner.run("complete") for _ in range(16)),
                                       browser_use_runner.run("unfinished", headless=True))
        assert results[:-1] == ["Found it."] * 16
        assert results[-1].startswith(browser_use_runner.FAILURE)
        await browser_use_runner.shutdown()

    asyncio.run(exercise())
    assert len(browsers) == 1 and browsers[0].stopped


def test_worker_threads_wake_async_event_subscribers(monkeypatch):
    monkeypatch.setattr(db, "insert", lambda *_: None)
    bus = EventBus()

    async def exercise():
        queue = bus.subscribe()
        consumer = asyncio.create_task(queue.get())
        await asyncio.sleep(0)
        await asyncio.to_thread(bus.publish, "device.online", session_id="synthetic")
        assert (await asyncio.wait_for(consumer, 1))["type"] == "device.online"
        bus.unsubscribe(queue)
        assert not bus._subs

    asyncio.run(exercise(), debug=True)


def test_parallel_phone_replies_wake_commands_without_a_poll(monkeypatch):
    from app.main import app

    command_events = asyncio.Queue()
    monkeypatch.setattr(phone, "_device", {"online": True, "last_seen": db.now(), "info": {}})
    monkeypatch.setattr(phone.bus, "publish", lambda event, payload, **_: command_events.put_nowait(payload))
    monkeypatch.setattr(phone.db.settings, "app_token", "")

    async def exercise():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            commands = [asyncio.create_task(phone.command("snapshot", {"index": index}, timeout=2))
                        for index in range(24)]
            pending = [await asyncio.wait_for(command_events.get(), 1) for _ in commands]
            responses = await asyncio.gather(*(client.post("/api/v1/phone/result", json={
                "cmd_id": item["cmd_id"], "ok": True, "data": item["args"],
            }) for item in reversed(pending)))
            assert all(response.json() == {"accepted": True} for response in responses)
            assert await asyncio.gather(*commands) == [{"index": index} for index in range(24)]
            assert not phone._waiting

    asyncio.run(exercise(), debug=True)


def test_plain_app_open_skips_paid_memory_extraction(monkeypatch):
    from app import knowledge
    from app.llm import llm

    monkeypatch.setattr(llm, "active", lambda: ["fake"])

    async def unexpected(*args, **kwargs):
        raise AssertionError("A plain site open should not call the memory model")

    monkeypatch.setattr(llm, "json", unexpected)
    assert asyncio.run(knowledge.extract_turn("Open YouTube!", device="desktop")) == {"skipped": True}
