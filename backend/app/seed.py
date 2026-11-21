"""Demo personal context, loaded once into an empty database (run `python -m app.seed --reset` to reload)."""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone

from . import db, memory
from .config import settings

IST = timezone(timedelta(hours=5, minutes=30))


def tracker_url() -> str:
    base = settings.public_base_url.rstrip("/") or f"http://127.0.0.1:{settings.port}"
    return f"{base}/demo/tracker"


def seed(force: bool = False) -> bool:
    if db.get_profile() and not force:
        return False
    if force:
        for t in ("profile", "entities", "memories"):
            db.execute(f"DELETE FROM {t}")
    today = datetime.now(IST)
    d = lambda days: (today + timedelta(days=days)).strftime("%d %b %Y")  # noqa: E731

    for k, v in {"name": "Arjun", "city": "Hyderabad", "preferred_language": "te-IN (Telugu, comfortable with English)",
                 "work": "Engineering lead for Project Atlas at a fintech startup",
                 "communication_style": "Short, friendly messages; WhatsApp for team, email for clients"}.items():
        db.set_profile(k, v, source="seed")

    # Demo addresses use the reserved example.com domain — replace with real test inboxes before live sends.
    # Ankit deliberately has no email so the "what's Ankit's email?" placeholder can be shown.
    people = [
        ("ent_raj_kumar", "Raj Kumar", ["Raj", "RK"], "+91 90000 00001", "raj.kumar@example.com",
         "Teammate — backend engineer on Project Atlas"),
        ("ent_raj_malhotra", "Raj Malhotra", ["Raj", "Raj uncle"], "+91 90000 00002", "raj.malhotra@example.com",
         "Landlord (flat in Gachibowli)"),
        ("ent_ankit", "Ankit Sharma", ["Ankit"], "+91 90000 00003", None, "Teammate — mobile engineer on Project Atlas"),
        ("ent_priya", "Priya Reddy", ["Priya", "Priya garu"], "+91 90000 00004", "priya.reddy@example.com",
         "Product manager, Project Atlas"),
        ("ent_amma", "Lakshmi", ["Amma", "Mom"], "+91 90000 00005", None, "Mother"),
    ]
    for eid, name, aliases, phone, mail, rel in people:
        ids = {"phone": phone, **({"email": mail} if mail else {})}
        memory.upsert_entity(entity_id=eid, type="person", canonical_name=name, aliases=aliases,
                             identifiers=ids, relationship=rel, source="seed")
    memory.upsert_entity(entity_id="ent_atlas", type="project", canonical_name="Project Atlas", aliases=["Atlas"],
                         notes=f"UPI payments app. Sprint tracker: {tracker_url()} . Launch target {d(12)}.", source="seed")

    facts = [
        ("semantic", f"Project Atlas sprint tracker is at {tracker_url()}", "ent_atlas", "seed", False),
        ("semantic", "Raj Kumar owns the payments API integration on Project Atlas", "ent_raj_kumar", "seed", False),
        ("semantic", "Ankit Sharma owns the Android app checkout flow on Project Atlas", "ent_ankit", "seed", False),
        ("semantic", "Priya Reddy prefers weekly progress reports as a short deck", "ent_priya", "seed", False),
        ("procedural", "When sharing reports with the team, Arjun sends a short WhatsApp note plus the deck", None, "seed", False),
        ("context", f"TSSPDCL electricity bill of ₹1,240 for the Gachibowli flat is due on {d(3)} (from SMS)", None, "sms", False),
        ("context", f"Airtel Xstream broadband bill of ₹799 is due on {d(6)} (from SMS)", None, "sms", False),
        ("context", f"House rent of ₹28,000 to Raj Malhotra is due on the 1st of every month", "ent_raj_malhotra", "user", True),
        ("context", f"Amazon order 'Noise-cancelling headphones' is out for delivery today, {d(0)} (from SMS)", None, "sms", False),
        ("context", f"Dentist appointment at Apollo Dental, Kondapur on {d(2)} at 6:30 PM (from SMS)", None, "sms", False),
        ("episodic", f"Missed call from Raj Kumar yesterday ({d(-1)} 7:40 PM)", "ent_raj_kumar", "call", False),
        ("episodic", f"Amma called on {d(-1)} asking about Diwali travel plans to Vijayawada", "ent_amma", "call", False),
    ]
    for cat, content, ent, src, sens in facts:
        memory.add_memory(content, category=cat, entity_id=ent, source=src, sensitive=sens)
    return True


if __name__ == "__main__":
    print("seeded" if seed(force="--reset" in sys.argv) else "already seeded (use --reset)")
