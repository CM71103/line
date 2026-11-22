import asyncio
import json

from app import tools_ext, youtube


def _run(coro):
    return asyncio.run(coro)


RESULTS = [{"video_id": f"aaaaaaaaaa{i}", "title": f"Kotlin course {i}", "channel": f"Chan {i}", "length": "1:00:00",
            "url": f"https://www.youtube.com/watch?v=aaaaaaaaaa{i}"} for i in range(4)]


def _setup(monkeypatch, decision):
    opened, asked = [], []

    async def fake_search(q, n=4):
        return RESULTS[:n]

    async def fake_choose(title, target, lines, options, **kw):
        asked.append({"title": title, "options": options, "free": kw.get("free_text", False)})
        return decision

    monkeypatch.setattr(youtube, "search", fake_search)
    monkeypatch.setattr(tools_ext, "_choose", fake_choose)
    monkeypatch.setattr("app.line.open_url", lambda url: opened.append(url) or True)
    return opened, asked


def test_play_video_plays_only_what_the_user_picked(monkeypatch):
    opened, asked = _setup(monkeypatch, {"approved": True, "choice": "aaaaaaaaaa2"})
    out = json.loads(_run(tools_ext.play_video("kotlin", device="desktop")))
    assert opened == ["https://www.youtube.com/watch?v=aaaaaaaaaa2"]
    assert out["status"] == "playing" and "you picked it" in out["message"] and "Kotlin course 2" in out["message"]
    assert [o["id"] for o in asked[0]["options"]] == ["aaaaaaaaaa0", "aaaaaaaaaa1", "aaaaaaaaaa2", "search"]


def test_play_video_plays_nothing_without_a_choice(monkeypatch):
    opened, _ = _setup(monkeypatch, None)                       # declined or no answer
    assert json.loads(_run(tools_ext.play_video("kotlin", device="desktop")))["status"] == "not_played" and opened == []
    opened, _ = _setup(monkeypatch, {"approved": False, "choice": None})
    assert json.loads(_run(tools_ext.play_video("kotlin", device="desktop")))["status"] == "not_played" and opened == []


def test_show_all_results_opens_the_results_page(monkeypatch):
    opened, _ = _setup(monkeypatch, {"approved": True, "choice": "search"})
    assert json.loads(_run(tools_ext.play_video("kotlin", device="desktop")))["status"] == "results_page"
    assert opened and opened[0].startswith("https://www.youtube.com/results?search_query=kotlin")


def test_nearby_asks_for_the_area_and_never_guesses(monkeypatch):
    seen = {}

    async def fake_search(q, **kw):
        seen["q"] = q
        return {"answer": "Try X", "results": [{"source": "example.com", "title": "X"}]}

    async def ask_area(title, target, lines, options, **kw):
        assert kw.get("free_text") and options == []
        return {"approved": True, "payload": {"value": "Banjara Hills, Hyderabad"}}

    monkeypatch.setattr("app.webintel.search", fake_search)
    monkeypatch.setattr(tools_ext, "_choose", ask_area)
    monkeypatch.setattr("app.line.open_url", lambda url: True)
    out = json.loads(_run(tools_ext.nearby("restaurants")))
    assert out["area"] == "Banjara Hills, Hyderabad" and "Banjara Hills" in seen["q"] and "maps" in out["maps_url"]


def test_nearby_without_an_answer_says_it_needs_the_area(monkeypatch):
    async def no_answer(*a, **k):
        return None
    monkeypatch.setattr(tools_ext, "_choose", no_answer)
    out = json.loads(_run(tools_ext.nearby("pharmacy")))
    assert out["status"] == "no_area" and "don't store" in out["message"]


def test_where_follows_act_on_then_the_device_in_use(monkeypatch):
    from app import devices
    monkeypatch.setattr(devices, "target", lambda: "desktop")           # the user chose PC
    with devices.request_device("phone"):                               # ...and is typing on the phone
        assert devices.where() == "desktop"                             # so it happens on the PC
        assert devices.where("phone") == "phone"                        # unless they said "on my phone"
    monkeypatch.setattr(devices, "target", lambda: "")                  # no choice made
    with devices.request_device("phone"):
        assert devices.where() == "phone"                               # follow where they are
    assert devices.where("laptop") == "desktop"


def test_placeholder_values_are_caught_but_dictated_text_is_not():
    from app.agent import placeholder_in
    assert placeholder_in({"who": "<recipient name>"}) == "<recipient name>"
    assert placeholder_in({"url": "https://example.com/page"}) == "example.com"
    assert placeholder_in({"to": "john doe"}) == "john doe"
    assert placeholder_in({"to": "Ravi", "items": ["[insert date]"]}) == "[insert date]"
    # the user's own words in a free-text field are never second-guessed
    assert placeholder_in({"what": "tell him <name> is coming"}) is None
    assert placeholder_in({"site": "bloomberg.com", "query": "kotlin tutorial", "to": "Raj <raj@mail.com>"}) is None


def test_ask_user_returns_the_choice_a_typed_answer_or_no_answer(monkeypatch):
    async def pick(title, target, lines, options, **kw):
        return {"approved": True, "choice": "o2"}
    monkeypatch.setattr(tools_ext, "_choose", pick)
    assert json.loads(_run(tools_ext.ask_user("Which Raj?", ["Raj Kumar", "Raj Sharma"]))) == {"answered": True, "answer": "Raj Sharma"}

    async def typed(title, target, lines, options, **kw):
        return {"approved": True, "payload": {"value": "the one from college"}}
    monkeypatch.setattr(tools_ext, "_choose", typed)
    assert json.loads(_run(tools_ext.ask_user("Which Raj?")))["answer"] == "the one from college"

    async def silence(*a, **k):
        return None
    monkeypatch.setattr(tools_ext, "_choose", silence)
    out = json.loads(_run(tools_ext.ask_user("Which Raj?", ["Raj Kumar", "Raj Sharma"])))
    assert out["answered"] is False and "Do not guess" in out["note"]


def test_both_prompts_carry_the_ask_policy():
    from app import persona
    assert "ask_user" in persona.ASK_POLICY and "placeholder" in persona.ASK_POLICY
    assert "play_video" in persona.ROUTING_RULES and "nearby" in persona.ROUTING_RULES
