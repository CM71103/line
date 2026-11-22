"""Telugu and Hindi number words to digits, in code, before the model sees the text.

"aidu vandalu" is 500 and "paanch sau" is 500, but a language model reading them as loose words can hear a different
amount, and amounts matter (a payment, a budget, a quantity). So a phrase with a multiplier (hundred, thousand, lakh) is
rewritten as digits and the original words are kept beside it: "aidu vandalu" becomes "500 (aidu vandalu)".
Only phrases that contain a multiplier are touched, so ordinary words are never changed."""

from __future__ import annotations

import re

_UNITS = {
    # Telugu, romanised then script
    "okati": 1, "ఒకటి": 1, "rendu": 2, "రెండు": 2, "moodu": 3, "mudu": 3, "మూడు": 3, "naalugu": 4, "nalugu": 4, "నాలుగు": 4,
    "aidu": 5, "ఐదు": 5, "aaru": 6, "ఆరు": 6, "edu": 7, "ఏడు": 7, "enimidi": 8, "ఎనిమిది": 8, "tommidi": 9, "తొమ్మిది": 9,
    "padi": 10, "పది": 10,
    # Hindi
    "ek": 1, "एक": 1, "do": 2, "दो": 2, "teen": 3, "तीन": 3, "char": 4, "chaar": 4, "चार": 4, "paanch": 5, "panch": 5,
    "पांच": 5, "पाँच": 5, "chhe": 6, "chhah": 6, "छह": 6, "छः": 6, "saat": 7, "सात": 7, "aath": 8, "आठ": 8, "nau": 9, "नौ": 9,
    "das": 10, "दस": 10,
    # tens (Telugu, then Hindi)
    "iravai": 20, "ఇరవై": 20, "muppai": 30, "ముప్పై": 30, "nalabhai": 40, "నలభై": 40, "yabhai": 50, "యాభై": 50,
    "aravai": 60, "అరవై": 60, "debbai": 70, "డెబ్బై": 70, "enabhai": 80, "ఎనభై": 80, "tombhai": 90, "తొంభై": 90,
    "bees": 20, "बीस": 20, "tees": 30, "तीस": 30, "chaalis": 40, "चालीस": 40, "pachaas": 50, "पचास": 50, "saath": 60, "साठ": 60,
    "sattar": 70, "सत्तर": 70, "assi": 80, "अस्सी": 80, "nabbe": 90, "नब्बे": 90,
}
_MULTS = {
    "vanda": 100, "vandalu": 100, "వంద": 100, "వందలు": 100, "sau": 100, "सौ": 100,
    "veyyi": 1000, "veyyilu": 1000, "vayyi": 1000, "వెయ్యి": 1000, "వేలు": 1000, "hazaar": 1000, "hazar": 1000, "हज़ार": 1000, "हजार": 1000,
    "laksha": 100000, "lakshalu": 100000, "లక్ష": 100000, "లక్షలు": 100000, "lakh": 100000, "lakhs": 100000, "लाख": 100000,
}
_WORD = re.compile(r"[\wऀ-ॿఀ-౿]+", re.UNICODE)


def normalize(text: str) -> str:
    """Rewrite number phrases that contain a multiplier as digits, keeping the original words in brackets."""
    if not text:
        return text
    words = [(m.start(), m.end(), m.group().lower()) for m in _WORD.finditer(text)]
    out, i, last = [], 0, 0
    while i < len(words):
        if words[i][2] not in _UNITS and words[i][2] not in _MULTS:
            i += 1
            continue
        j, total, cur, has_mult = i, 0, 0, False
        while j < len(words) and (words[j][2] in _UNITS or words[j][2] in _MULTS):
            w = words[j][2]
            if w in _MULTS:
                total += (cur or 1) * _MULTS[w]
                cur, has_mult = 0, True
            else:
                cur = _UNITS[w]
            j += 1
        if has_mult:
            total += cur
            start, end = words[i][0], words[j - 1][1]
            out.append(text[last:start])
            out.append(f"{total} ({text[start:end]})")
            last = end
        i = j
    out.append(text[last:])
    return "".join(out)
