"""Plain text for a personal assistant: replies are read aloud and shown in a chat, so markdown syntax must not leak."""

from __future__ import annotations

import re

_BOLD = re.compile(r"(\*\*|__)(.+?)\1", re.S)
_ITALIC = re.compile(r"(?<![\w*])\*(?!\s)([^*\n]+?)(?<!\s)\*(?![\w*])")
_BULLET = re.compile(r"^[ \t]*[-*•]\s+", re.M)
_HEADING = re.compile(r"^[ \t]*#{1,6}\s*", re.M)
_NUMBERED = re.compile(r"^[ \t]*(\d+)[.)]\s+", re.M)
_LINK = re.compile(r"\[([^\]]+)\]\((https?://[^)]+)\)")


_ADDRESS = re.compile(r"^\s*(?:(?:hey|hi|hello|ok|okay|yo|hey there)[\s,]+)?(?:friday|unequal)\b[\s,.:!-]*", re.I)


def strip_address(text: str) -> str:
    """'Hey Friday, play ...' -> 'play ...' (the assistant answers to its name; a bare 'Hey Friday' stays as it is)."""
    out = _ADDRESS.sub("", text or "", count=1)
    return out.strip() or (text or "").strip()


def plain(text: str) -> str:
    """Strip markdown (bold, italics, headings, backticks) and normalise bullets to '• ', one item per line."""
    if not text:
        return text
    t = _LINK.sub(r"\1", text)
    t = _BOLD.sub(r"\2", t)
    t = _ITALIC.sub(r"\1", t)
    t = _HEADING.sub("", t)
    t = t.replace("`", "")
    # a model sometimes puts "- item" bullets inline in one paragraph: split them onto their own lines
    t = re.sub(r"(?<=[.:!?”\"')\]])\s+-\s+(?=[A-Z0-9])", "\n- ", t)
    t = _BULLET.sub("• ", t)
    t = _NUMBERED.sub(lambda m: f"{m.group(1)}. ", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()
