"""Email over SMTP/IMAP (Gmail with an App Password works out of the box).

Sending happens only after explicit user approval (enforced by the Comms Agent); the result reports what the
SMTP server actually accepted — we never claim delivery we can't verify."""

from __future__ import annotations

import asyncio
import email
import imaplib
import mimetypes
import re
import smtplib
import ssl
from datetime import datetime, timedelta
from email.header import decode_header, make_header
from email.message import EmailMessage
from email.utils import formataddr, make_msgid, parsedate_to_datetime
from pathlib import Path

from .config import settings


def configured() -> bool:
    return bool(settings.email_address and settings.email_password)


def _send_sync(to: list[str], subject: str, body: str, attachments: list[Path]) -> dict:
    msg = EmailMessage()
    msg["From"] = formataddr((settings.email_from_name, settings.email_address))
    msg["To"] = ", ".join(to)
    msg["Subject"] = subject
    msg["Message-ID"] = make_msgid(domain=settings.email_address.split("@")[-1])
    msg.set_content(body)
    for p in attachments:
        ctype, _ = mimetypes.guess_type(p.name)
        maintype, subtype = (ctype or "application/octet-stream").split("/", 1)
        msg.add_attachment(p.read_bytes(), maintype=maintype, subtype=subtype, filename=p.name)
    with smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, context=ssl.create_default_context(), timeout=30) as s:
        s.login(settings.email_address, settings.email_password)
        refused = s.send_message(msg)
    accepted = [a for a in to if a not in refused]
    return {"message_id": msg["Message-ID"], "accepted": accepted, "refused": list(refused)}


async def send(to: list[str], subject: str, body: str, attachments: list[Path] | None = None) -> dict:
    return await asyncio.to_thread(_send_sync, to, subject, body, attachments or [])


def _dec(v: str | None) -> str:
    if not v:
        return ""
    try:
        return str(make_header(decode_header(v)))
    except Exception:
        return v


def _text_of(msg: email.message.Message) -> str:
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() == "text/plain" and "attachment" not in str(part.get("Content-Disposition", "")):
                try:
                    return part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "replace")
                except Exception:
                    continue
        for part in msg.walk():
            if part.get_content_type() == "text/html":
                html = part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "replace")
                return re.sub(r"<[^>]+>", " ", html)
        return ""
    try:
        return msg.get_payload(decode=True).decode(msg.get_content_charset() or "utf-8", "replace")
    except Exception:
        return str(msg.get_payload())


def _search_sync(terms: list[str], days: int, limit: int) -> list[dict]:
    since = (datetime.now() - timedelta(days=days)).strftime("%d-%b-%Y")
    with imaplib.IMAP4_SSL(settings.imap_host, timeout=30) as m:
        m.login(settings.email_address, settings.email_password)
        m.select("INBOX", readonly=True)
        ids: list[bytes] = []
        if terms:
            for t in terms[:4]:
                t = t.replace('"', "")
                typ, data = m.search(None, "SINCE", since, "TEXT", f'"{t}"')
                if typ == "OK":
                    ids += data[0].split()
        else:
            typ, data = m.search(None, "SINCE", since)
            if typ == "OK":
                ids = data[0].split()
        ids = sorted(set(ids), key=int, reverse=True)[:limit]
        out = []
        for i in ids:
            typ, data = m.fetch(i, "(BODY.PEEK[])")
            if typ != "OK" or not data or not isinstance(data[0], tuple):
                continue
            msg = email.message_from_bytes(data[0][1])
            try:
                when = parsedate_to_datetime(msg.get("Date")).isoformat(timespec="minutes")
            except Exception:
                when = msg.get("Date", "")
            out.append({"id": i.decode(), "from": _dec(msg.get("From")), "to": _dec(msg.get("To")),
                        "subject": _dec(msg.get("Subject")), "date": when,
                        "text": " ".join(_text_of(msg).split())[:2500]})
        return out


def _latest_sync(n: int) -> list[dict]:
    """The newest n messages by position: one SELECT and n small fetches (about a second, however big the inbox)."""
    with imaplib.IMAP4_SSL(settings.imap_host, timeout=30) as m:
        m.login(settings.email_address, settings.email_password)
        typ, data = m.select("INBOX", readonly=True)
        total = int(data[0]) if typ == "OK" and data and data[0] else 0
        out = []
        for i in range(total, max(total - n, 0), -1):
            typ, data = m.fetch(str(i), "(BODY.PEEK[]<0.60000>)")          # headers + the start of the body is plenty
            if typ != "OK" or not data or not isinstance(data[0], tuple):
                continue
            msg = email.message_from_bytes(data[0][1])
            try:
                when = parsedate_to_datetime(msg.get("Date")).isoformat(timespec="minutes")
            except Exception:
                when = msg.get("Date", "")
            out.append({"id": str(i), "from": _dec(msg.get("From")), "to": _dec(msg.get("To")),
                        "subject": _dec(msg.get("Subject")), "date": when, "text": " ".join(_text_of(msg).split())[:1500]})
        return out


async def latest(n: int = 5) -> list[dict]:
    return await asyncio.to_thread(_latest_sync, max(1, min(n, 20)))


async def search(terms: list[str], days: int = 14, limit: int = 15) -> list[dict]:
    return await asyncio.to_thread(_search_sync, terms, days, limit)
