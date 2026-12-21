"""addressed_to_agent: was that sentence meant for Line? (ported from Freefall's decider, decide/base.py)

The microphone is open all day, so it hears the room: a phone call in Telugu, someone in the kitchen in Hindi, a
video's own audio, a sentence meant for another person. Line used to act on any of it once it had answered you
recently ("And I will join you" opened a search). Freefall asks one small question about each chunk of speech before
the planner ever sees it -- "is this a request addressed to the assistant, or background talk?" -- and defaults to
ignoring it when the answer is unclear.

The order here is cheapest first, so the common cases cost nothing:

  1. you held the talk key / turned the mic on by hand      -> pass, always
  2. "Hey Line" anywhere in the sentence                    -> pass, always
  3. a command Line already knows by heart ("scroll down")  -> pass, no model (the fast path stays fast)
  4. the sentence is shaped like a request                  -> pass, no model
  5. an answer to what Line just said ("yes", "the second one"), but only while a reply is fresh
  6. shaped like you talking to someone else ("I will join you") -> ignore, no model
  7. anything else, including other languages with no request word -> one fast-tier YES/NO call, <= ~0.6 s,
     and ignore when it is slow or unsure (the default is to ignore, never to act)

Only step 7 spends anything. Keys are never logged here; neither is the sentence (the log keeps a short excerpt, the
same as the rest of the speech path).
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from dataclasses import dataclass

log = logging.getLogger("line.speech_gate")

# Verbs that open something you want done. Same family as the bar's command words and the rules in instant.py.
_COMMAND_WORDS = frozenset("""
open opened launch start play pause stop resume close shut quit exit mute unmute scroll click tap press type write
search find google look show bring take go set make turn send tell call read check summarize summarise explain
translate remind schedule cancel delete remove move put arrange tile maximize minimize switch next previous back
forward refresh reload zoom skip copy paste save remember note add create fix run build download upload install
book order buy pay compare new repeat again volume brightness lock sleep restart louder quieter brighter darker dim
softer louder warmer colder faster slower bigger smaller hide unhide focus unfocus
""".split())

# A sentence that opens with one of these is somebody talking about something, not asking Line for it.
_STATEMENT_WORDS = frozenset("""
i i'm im i'll ill i've ive we we're we're our us he he's hes she she's shes they they're theyre it it's its
you you're you're your my mine me him her them his hers their there here this that these those
and but so because if when while though although however anyway actually basically
""".split())

_FILLER = re.compile(r"^(?:(?:ok|okay|so|now|and|then|please|um|uh|hmm|yeah|alright|all right|right|also|just|well|"
                     r"great|nice|cool|good|perfect|awesome|super|fine|thanks|thank you|done|got it)[\s,.!]+)+", re.I)

# Request words in the languages the owner actually speaks. These make a sentence a request whatever its shape.
_REQUEST_WORDS = re.compile(
    r"(?:ఓపెన్|ప్లే|చెయ్యి|చేయి|చెయ్|చూపించు|చూపు|పెట్టు|చెప్పు|ఆపు|వెతుకు|తెరువు|మూసేయ్|తెరవు|తెరచు|ఏమిటి|ఎంత|ఎలా|ఎక్కడ|ఎప్పుడు|ఎవరు|"
    r"करो|खोलो|खोल|चलाओ|चला|दिखाओ|बताओ|रोको|बंद|लगाओ|ढूंढो|क्या|कितना|कैसे|कहाँ|कब|कौन|"
    r"খোলো|করো|দেখাও|বলো|বন্ধ|"
    r"\b(?:cheyyi|chey|chupinchu|cheppu|aapu|kholo|chalao|dikhao|batao|karo|roko|koro|dekhao|bolo)\b)", re.I)

# Words about Line's own world: a question with one of these is for Line, not for the room.
_TOPICS = re.compile(
    r"\b(?:line|weather|news|mail|mails|email|emails|inbox|calendar|meeting|reminder|alarm|timer|"
    r"youtube|gmail|maps|google|github|spotify|whatsapp|netflix|zomato|chrome|edge|brave|calculator|notepad|"
    r"volume|brightness|screen|tab|tabs|window|windows|browser|music|song|video|playlist|file|folder|download|"
    r"stock|stocks|groww|share|market|screenshot|battery|wifi|bluetooth)\b", re.I)

_WAKE_ANY = re.compile(r"\b(?:hey|hi|hello|ok|okay|yo|hai|hay)\s*[,.]?\s*(?:line|lyne|lain|lion|lines|friday)\b"
                       r"|\ba\s+line\s*[.,!]", re.I)

# A short answer to a question Line just asked.
_ANSWER = re.compile(
    r"^(?:yes|yeah|yep|yah|no|nope|nah|ok|okay|sure|correct|right|wrong|stop|wait|cancel|never\s*mind|forget\s*it|"
    r"do\s*it|go\s*ahead|please\s*do|not\s*now|both|all\s*of\s*them|everything|"
    r"(?:the\s+)?(?:first|second|third|fourth|fifth|last|next|other)\s+(?:one|option|tab|video|mail|email)|"
    r"(?:that|this)\s+one|option\s+(?:one|two|three|1|2|3)|number\s+\w+)\b", re.I)

# Bare acknowledgements: they answer Line's own question, and mean nothing when nothing was asked.
_ACK = frozenset("ok okay yes yeah yep yup no nope nah sure correct right hmm mm ah oh".split())

# "more", "again", "a little more": a repeat of what Line just did, so it needs an exchange to repeat.
_CONTINUE = re.compile(r"^(?:that'?s? it|more|a (?:little|bit|bit more|little more)|once more|one more time|again|"
                       r"keep going|keep scrolling|do it again|same again|continue)$", re.I)

# A question, whoever it was aimed at. Line answering one costs nothing; ignoring the owner's costs everything.
_QUESTION_WORDS = frozenset("what what's whats how when where who why which whose is are was were can could will "
                            "would do does did should shall may might".split())

# "can you ...", "would you ...", "could you ...": a request wearing a question's clothes.
_POLITE = re.compile(r"^(?:please\s+)?(?:can|could|would|will|do)\s+you\b", re.I)

_SCRIPT = re.compile(r"[\u0900-\u097F\u0C00-\u0C7F\u0980-\u09FF\u0B80-\u0BFF\u0A80-\u0AFF\u0600-\u06FF]")

MAX_WORDS = 40                    # longer than this is not a spoken command to a bar; it is a paragraph or a video
MODEL_BUDGET_S = 0.6              # the fast call is timeboxed: past this, the answer is "not for me"
_FILLER_WORDS = {"and", "but", "so", "then", "okay", "ok", "now", "also", "well", "just"}


@dataclass
class Verdict:
    addressed: bool
    by: str = ""              # which rule decided, in plain words for the log
    ms: float = 0.0

    def as_dict(self) -> dict:
        return {"addressed": self.addressed, "addressed_by": self.by}


def _first(text: str) -> str:
    """"And I will join you" -> "i": the word before anything else decides the shape."""
    t = _FILLER.sub("", (text or "").strip()).strip(" ,.!?-—")
    word = (t.split() or [""])[0].lower()
    return re.sub(r"[^\w'’]", "", word)


def _words(text: str) -> int:
    return len(re.findall(r"\w+", text or "", re.UNICODE))


def _wake(text: str) -> bool:
    from .chain import WAKE
    return bool(WAKE.match(text or "") or _WAKE_ANY.search(text or ""))


def _known_command(text: str) -> bool:
    """A command Line's own rules already understand: it must never wait for a judgement (the fast path)."""
    from . import chain, instant
    try:
        if instant.match(text) or chain.is_move(text):
            return True
        if instant.screen_request(text):
            return True
    except Exception as exc:                       # a rule engine that cannot answer must not hide the speech
        log.warning("speech gate: the rule check failed (%s)", type(exc).__name__)
    return False


def _understood(text: str) -> bool:
    """The sentence classifier read it as a request with high confidence ("open Zomato on my phone")."""
    from . import intent
    try:
        clause = intent.classify_clause(text)
    except Exception:
        return False
    return float(getattr(clause, "confidence", 0) or 0) >= 0.9 and str(getattr(clause, "route", "")).startswith(("tool:", "plan"))


def local(text: str, *, followup: bool = False) -> Verdict | None:
    """The free decision. None means "I cannot tell without asking a model"."""
    t = (text or "").strip()
    if not t:
        return Verdict(False, "nothing was heard")
    if _words(t) > MAX_WORDS:
        return Verdict(False, "it was too long to be a command to Line")
    if _wake(t):
        return Verdict(True, "you said Hey Line")
    if _known_command(t):
        return Verdict(True, "a command Line runs by heart")
    first = _first(t)
    if followup and (_ANSWER.match(t) or _CONTINUE.match(t.strip(" .!?"))):
        return Verdict(True, "it answers what Line just said")
    if first in _ACK and _words(t) <= 2:
        return Verdict(False, "a bare yes/ok with nothing of Line's to answer")
    words = re.findall(r"\w+", t.lower())
    if first in _COMMAND_WORDS or _REQUEST_WORDS.search(t):
        return Verdict(True, "it starts like a request")
    if _words(t) <= 3 and any(w in _COMMAND_WORDS for w in words):   # "brighter", "a bit louder"
        return Verdict(True, "a short command, and it names one Line knows")
    if _TOPICS.search(t):
        return Verdict(True, "it asks about something Line handles")
    if _understood(t):
        return Verdict(True, "Line understood it as a request")
    if _POLITE.match(t):
        return Verdict(True, "you asked Line to do something")
    if first in _QUESTION_WORDS:
        return Verdict(True, "it is a question, and answering one costs nothing")
    if first in _STATEMENT_WORDS:
        return Verdict(False, "it sounds like you talking to someone else")
    if t.endswith("?"):
        return None                                   # a question with no clear topic: ask the fast model
    if _SCRIPT.search(t):
        return None                                   # Telugu / Hindi / Bengali with no request word: ask
    if _words(t) <= 3:
        return Verdict(False, "too short to be a request and nothing in it for Line")
    return None


_SYSTEM = ("You decide whether a spoken sentence was addressed to a desktop voice assistant. "
           "Answer only YES or NO on one line. YES for a request, question or instruction meant for the assistant. "
           "NO for background talk: a conversation with someone else, a phone call, a video or TV, singing, or a "
           "sentence about other people. When you are not sure, answer NO.")


async def _ask_model(text: str, budget: float) -> bool | None:
    """YES/NO from the fast tier. None when it could not answer inside the budget."""
    from .llm import llm

    async def call() -> str:
        return await llm.text(_SYSTEM, f"Sentence: {text[:400]}", tier="fast", max_tokens=8)

    try:
        answer = await asyncio.wait_for(call(), timeout=budget)
    except asyncio.TimeoutError:
        log.info("speech gate: the fast model did not answer in %.2f s; ignored", budget)
        return None
    except Exception as exc:  # noqa: BLE001 -- no key, no network, a refused model: all mean "not for me"
        log.info("speech gate: the fast model could not answer (%s); ignored", type(exc).__name__)
        return None
    said = (answer or "").strip().lower()
    if said.startswith("yes"):
        return True
    if said.startswith("no"):
        return False
    return None


async def judge(text: str, *, talk_key: bool = False, followup: bool = False,
                budget: float = MODEL_BUDGET_S) -> Verdict:
    """Was this utterance meant for Line? Cheap rules first, one timeboxed fast-model call last, ignore by default."""
    t0 = time.perf_counter()

    def done(v: Verdict) -> Verdict:
        v.ms = round((time.perf_counter() - t0) * 1000, 1)
        return v

    if talk_key:
        return done(Verdict(True, "you held the talk key"))
    decided = local(text, followup=followup)
    if decided is not None:
        return done(decided)
    answer = await _ask_model(text, budget)
    if answer is True:
        return done(Verdict(True, "the fast model judged it a request"))
    if answer is None:
        return done(Verdict(False, "unclear, and Line ignores what it cannot recognise"))
    return done(Verdict(False, "the fast model judged it background talk"))
