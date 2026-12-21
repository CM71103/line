"""Do not act on speech that was not meant for Line (Freefall's `addressed_to_agent`, decide/base.py).

The microphone is open all day, so it hears the room: a phone call in Telugu, someone in the kitchen in Hindi, a
video's own audio. Line used to answer any of it once it had replied recently -- the owner's log has "And I will join
you", "I just don't forget" and a Bengali sentence from the next room being run as commands. The gate has to keep
three promises at once, and these tests hold it to all three:

  * background talk is ignored, without a model call, and by default when nothing is sure;
  * "Hey Line" and the talk key always pass, and a command Line already knows ("scroll down") never waits for a model;
  * a real request in Telugu, Hindi or English still gets through, including one the rules cannot read.
"""
import asyncio

import pytest

from app import speech_gate, voice

BACKGROUND = [
    "And I will join you",
    "I just don't forget",
    "so anyway i told him to call me later",
    "we have to leave tomorrow morning",
    "he is not coming today",
    "it was like that only",
    "ok",
    "yes",
]


@pytest.mark.parametrize("text", BACKGROUND)
def test_background_talk_is_ignored_without_a_model(text, monkeypatch):
    """A sentence about other people is decided locally: no key, no network, no model."""
    from app.llm import llm

    async def boom(*a, **k):
        raise AssertionError("the gate must not call a model for obvious background talk")

    monkeypatch.setattr(llm, "text", boom)
    verdict = asyncio.run(speech_gate.judge(text))
    assert verdict.addressed is False
    assert verdict.by


def test_the_owners_three_log_lines_are_ignored():
    """These are from backend/data/line.log: room conversation Line answered as commands."""
    for text in ("And I will join you", "I just don't forget"):
        verdict = speech_gate.local(text)
        assert verdict is not None and not verdict.addressed, text


@pytest.mark.parametrize("text", [
    "scroll down",
    "next tab",
    "open the calculator and search 30 plus 44",
    "Hey Line, open YouTube",
    "hey line open youtube",
    "open youtube",
    "close all the 4 chrome tabs",
    "click on the second video",
    "play the latest video of Fireship",
    "what's the weather in Bangalore",
    "can you open chrome",
    "brighter",
    "a bit louder",
    "my github",
    "whats the time",
    "how many tabs are open",
])
def test_requests_pass_without_a_model(text, monkeypatch):
    from app.llm import llm

    async def boom(*a, **k):
        raise AssertionError(f"a clear request must not wait for a model: {text!r}")

    monkeypatch.setattr(llm, "text", boom)
    assert asyncio.run(speech_gate.judge(text)).addressed is True


def test_telugu_and_hindi_requests_pass_on_their_request_word():
    for text in ("యూట్యూబ్ ఓపెన్ చెయ్యి", "యూట్యూబ్ తెరవు", "यूट्यूब खोलो", "मौसम क्या है"):
        verdict = speech_gate.local(text)
        assert verdict is not None and verdict.addressed, text


def test_a_held_talk_key_always_passes():
    """You pressed the key on purpose: even a sentence the rules would drop goes through."""
    verdict = asyncio.run(speech_gate.judge("And I will join you", talk_key=True))
    assert verdict.addressed is True and verdict.by == "you held the talk key"


def test_an_answer_passes_only_while_a_reply_is_fresh():
    from app import instant
    instant._last.update(action=None, at=0.0, label="")     # no earlier test's "close this tab" may still be repeating
    for text in ("yes", "the second one", "a little more"):
        assert asyncio.run(speech_gate.judge(text, followup=True)).addressed is True, text
        assert asyncio.run(speech_gate.judge(text, followup=False)).addressed is False, text
    assert asyncio.run(speech_gate.judge("again")).addressed is True     # a repeat word on its own is still a command


def test_an_unreadable_language_asks_the_fast_model(monkeypatch):
    """Bengali with no request word in it: the rules cannot tell, so the fast tier decides."""
    from app.llm import llm

    seen = []

    async def yes(system, user, *, tier="smart", max_tokens=0, **k):
        seen.append((tier, user))
        return "YES"

    monkeypatch.setattr(llm, "text", yes)
    verdict = asyncio.run(speech_gate.judge("আవిడ లేదు"))
    assert verdict.addressed is True and seen and seen[0][0] == "fast"

    async def no(system, user, *, tier="smart", max_tokens=0, **k):
        return "NO"

    monkeypatch.setattr(llm, "text", no)
    assert asyncio.run(speech_gate.judge("আవిడ లేదు")).addressed is False


def test_silence_from_the_model_means_ignore(monkeypatch):
    """The default is to ignore: a model that fails, hangs or rambles must never open the door."""
    from app.llm import llm

    async def broken(*a, **k):
        raise RuntimeError("no key")

    monkeypatch.setattr(llm, "text", broken)
    verdict = asyncio.run(speech_gate.judge("আవిడ లేదు"))
    assert verdict.addressed is False and "ignores" in verdict.by

    async def slow(*a, **k):
        await asyncio.sleep(1)

    monkeypatch.setattr(llm, "text", slow)
    verdict = asyncio.run(speech_gate.judge("আవిడ లేదు", budget=0.05))
    assert verdict.addressed is False


def test_judging_is_fast(monkeypatch):
    """The free path costs microseconds: the bar checks every utterance."""
    verdict = asyncio.run(speech_gate.judge("Hey Line, scroll down"))
    assert verdict.addressed and verdict.ms < 50


def test_transcribe_drops_what_was_not_for_line(monkeypatch):
    """voice.transcribe is the door: an ignored sentence comes back empty, with what was heard kept for the bar."""

    async def heard(audio, filename, content_type, language=None, use_keyterms=True, correct=None, timeout=45):
        return {"raw_text": "And I will join you", "text": "And I will join you", "language_code": "en-IN"}

    monkeypatch.setattr(voice, "_transcribe", heard)
    out = asyncio.run(voice.transcribe(b"wav", "a.wav", "audio/wav"))
    assert out["text"] == "" and out["heard"] == "And I will join you" and out["addressed"] is False

    out = asyncio.run(voice.transcribe(b"wav", "a.wav", "audio/wav", talk_key=True))
    assert out["text"] == "And I will join you" and out["addressed"] is True and "heard" not in out
