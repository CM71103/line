"""Language lock: the languages this user actually speaks, enforced in code.

Auto language detection on short, code-mixed Indian speech drifts to look-alike languages (Telugu heard as
Malayalam/Kannada/Tamil, Hindi as Marathi). Nothing downstream should trust a detected language that is outside the
set the user speaks:

  allowed()   the user's languages, in priority order (env VOICE_LANGUAGES, default Telugu, Hindi, English)
  primary()   the first one: used to re-read audio that drifted, and as the reply language when unsure
  conform()   map a detected language to an allowed one, and say whether it had to be corrected
  prompt()    one sentence for model prompts: reply only in these languages, never switch mid-sentence
"""

from __future__ import annotations

from .config import settings

NAMES = {"te-IN": "Telugu", "hi-IN": "Hindi", "en-IN": "English", "ta-IN": "Tamil", "kn-IN": "Kannada",
         "ml-IN": "Malayalam", "mr-IN": "Marathi", "bn-IN": "Bengali", "gu-IN": "Gujarati", "pa-IN": "Punjabi",
         "od-IN": "Odia"}
MIN_CONFIDENCE = 0.55          # below this, a detection that is not clearly one of the user's languages is re-read


def allowed() -> list[str]:
    langs = [x for x in (settings.voice_languages or []) if x]
    return langs or ["en-IN"]


def primary() -> str:
    return allowed()[0]


def conform(detected: str | None, probability: float | None = None) -> tuple[str, bool]:
    """(language, corrected). A detection inside the allowed set is kept (unless it is a low-confidence guess for a
    language we would not expect); anything else becomes the primary language."""
    ok = allowed()
    if detected and detected in ok:
        return detected, False
    if detected == "mr-IN" and "hi-IN" in ok:          # Marathi and Hindi share a script; the user speaks Hindi
        return "hi-IN", True
    return primary(), bool(detected and detected not in ("unknown", "auto"))


def needs_reread(detected: str | None, probability: float | None) -> bool:
    """True when the first pass should not be trusted: outside the allowed set, or a shaky guess."""
    if not detected or detected in ("unknown", "auto"):
        return False
    if detected not in allowed():
        return True
    return probability is not None and probability < MIN_CONFIDENCE and detected != "en-IN"


def prompt() -> str:
    names = ", ".join(NAMES.get(c, c) for c in allowed())
    return (f"The user speaks {names}. Reply only in those languages, in the one they used last. Never switch to any "
            f"other language, not even for a single word or mid-sentence.")
