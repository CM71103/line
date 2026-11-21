import asyncio

from app import devices, mcp_tools, router
from app.supervisor import Plan, supervisor


def test_line_routes_spoken_site_aliases_to_the_desktop_browser(monkeypatch):
    def unexpected(*args, **kwargs):
        raise AssertionError("A simple site open should be handed to The Line")

    monkeypatch.setattr(mcp_tools, "send_link_to_laptop", unexpected)
    monkeypatch.setattr(mcp_tools, "open_on_laptop", unexpected)
    monkeypatch.setattr(router, "engage", lambda device: "")
    monkeypatch.setattr(router.bus, "publish", lambda *args, **kwargs: None)

    result = asyncio.run(router.handle(
        "Open Y T, please!", source="voice", device="desktop", desktop_links_on_client=True,
    ))

    assert result["desktop_urls"] == ["https://www.youtube.com/"]
    assert "Opening YouTube" in result["reply"]
    assert result["plan_task"] is None


def test_opens_youtube_before_starting_background_inbox_work(monkeypatch):
    actions = []
    monkeypatch.setattr(devices, "status", lambda: {"phone": {"online": True}})
    monkeypatch.setattr(devices, "is_online", lambda device: device == "phone")
    monkeypatch.setattr(router.bus, "publish", lambda *args, **kwargs: None)

    async def open_app(*, app, search):
        actions.append(("open", app, search))
        return f"Opened {app} on the phone."

    def submit(instruction, *, source, plan, **kwargs):
        actions.append((source, plan.steps[0].agent, instruction))
        return {"id": source}

    monkeypatch.setattr(mcp_tools, "open_on_phone", open_app)
    monkeypatch.setattr(supervisor, "submit", submit)
    result = asyncio.run(router.handle(
        "Summarize mail and mean while play some video yt", source="voice", device="phone"
    ))

    assert actions == [
        ("open", "youtube", ""),
        ("media", "phone", "play some video yt"),
        ("background", "email", "Summarize mail"),
    ]
    assert result["plan_task"] == {"id": "background"}


def test_background_notification_contains_the_email_workers_result(monkeypatch):
    notifications = []
    monkeypatch.setattr(router.db, "query", lambda *args: [])
    monkeypatch.setattr(router.bus, "publish", lambda kind, data, **kwargs: notifications.append((kind, data)))
    task = {"id": "task_check", "source": "background", "status": "COMPLETED", "origin_device": "phone",
            "instruction": "Summarize the inbox"}
    plan = Plan(language="en-IN", intent_english=task["instruction"], steps=[])
    results = {"s1": {"role": "email", "title": "Inbox", "status": "COMPLETED",
                      "output": {"summary": "The sender moved the meeting to Thursday."}}}
    task["result"] = asyncio.run(supervisor._synthesize(task, plan, {"s1": {"id": "agent_check"}}, results))
    supervisor._publish_task_status(task)
    assert notifications == [("task.status", {
        "status": "COMPLETED", "source": "background", "origin_device": "phone",
        "instruction": "Summarize the inbox", "spoken": results["s1"]["output"]["summary"], "error": None,
    })]


def test_tools_accept_positional_and_keyword_calls(monkeypatch):
    """Regression: send_link_to_laptop(url) failed with 'takes 0 positional arguments'."""
    import webbrowser
    monkeypatch.setattr(webbrowser, "open", lambda url: True)
    monkeypatch.setattr(devices, "status", lambda: {})
    assert mcp_tools.send_link_to_laptop("https://www.youtube.com/") == "Opened on the laptop."
    assert mcp_tools.send_link_to_laptop(url="https://www.youtube.com/") == "Opened on the laptop."
