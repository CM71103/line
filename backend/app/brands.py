"""What the agent is doing, in words and logos.

`step_info(tool, args)` turns a raw tool call into a label ("Reading your calendar") and a brand key ("googlecalendar")
for the progress dropdown. The brand comes from the tool itself, or from its arguments when the tool is generic
(open_on_phone(app="youtube") -> youtube). Logo files live in web/public/logos/<brand>.svg (Simple Icons, monochrome)
and are served locally: nothing is fetched from a third party at runtime, so which services you use stays private.
Unknown brands simply show a neutral icon in the UI."""

from __future__ import annotations

import re
from urllib.parse import urlsplit

# apps / services the user may name, normalised to a logo key
APP_BRAND = {
    "youtube": "youtube", "yt": "youtube", "gmail": "gmail", "mail": "gmail", "email": "gmail", "whatsapp": "whatsapp",
    "spotify": "spotify", "maps": "googlemaps", "google maps": "googlemaps", "instagram": "instagram", "insta": "instagram",
    "netflix": "netflix", "chrome": "googlechrome", "google": "google", "linkedin": "linkedin", "twitter": "x", "x": "x",
    "amazon": "amazon", "flipkart": "flipkart", "phonepe": "phonepe", "gpay": "googlepay", "google pay": "googlepay",
    "paytm": "paytm", "swiggy": "swiggy", "zomato": "zomato", "uber": "uber", "telegram": "telegram", "calendar": "googlecalendar",
    "groww": "groww", "slack": "slack", "notion": "notion", "github": "github",
}
CHANNEL_BRAND = {"email": "gmail", "whatsapp": "whatsapp", "sms": "messages"}
DOMAIN_BRAND = {"youtube.com": "youtube", "youtu.be": "youtube", "mail.google.com": "gmail", "groww.in": "groww",
                "zomato.com": "zomato", "swiggy.com": "swiggy", "amazon.in": "amazon", "amazon.com": "amazon",
                "flipkart.com": "flipkart", "spotify.com": "spotify", "linkedin.com": "linkedin", "github.com": "github",
                "instagram.com": "instagram", "x.com": "x", "twitter.com": "x", "netflix.com": "netflix"}

# tool -> (label template, brand or None). {placeholders} come from the call's arguments.
TOOLS: dict[str, tuple[str, str | None]] = {
    "ask_memory": ("Looking through your memory", "unequal"), "about_me": ("Recalling what I know about you", "unequal"),
    "remember": ("Saving that to your memory", "unequal"), "whats_due": ("Checking what's due", "unequal"),
    "pending_tasks": ("Checking your pending work", "unequal"), "do_pending_tasks": ("Starting your pending work", "unequal"),
    "add_todo": ("Adding to your to-dos", "unequal"), "session_recap": ("Recalling our conversation", "unequal"),
    "my_calendar": ("Reading your calendar", "googlecalendar"), "read_inbox": ("Reading your email", "gmail"),
    "message_someone": ("Drafting a message to {who}", None),
    "search_web": ("Searching the web", "web"), "world_news": ("Reading the news", "web"),
    "read_page": ("Reading {site}", None),
    "open_on_phone": ("Opening {app} on your phone", None), "do_on_phone": ("Working on your phone", "phone"),
    "read_phone_screen": ("Looking at your phone screen", "phone"), "send_link_to_phone": ("Sending a link to your phone", "phone"),
    "open_on_laptop": ("Opening {app} on your laptop", "laptop"), "send_link_to_laptop": ("Opening a link on your laptop", "laptop"),
    "browse_in_background": ("Browsing in the background", "laptop"), "do_on_device": ("Handing work to your {device}", None),
    "run_task": ("Starting a team of agents", "agents"), "task_status": ("Checking on a task", "agents"),
    "my_devices": ("Checking your devices", "unequal"), "answer_approval": ("Recording your answer", "unequal"),
    "groww_portfolio": ("Checking your Groww portfolio", "groww"), "groww_price": ("Getting prices from Groww", "groww"),
    "groww_orders": ("Reading your Groww orders", "groww"), "groww_place_order": ("Preparing your Groww order", "groww"),
    "groww_cancel_order": ("Preparing to cancel a Groww order", "groww"),
}


# Single source of truth for how each service looks in every UI (web app, notification bar): the light's color and the
# logo file. Colors are the brands' published ones (Simple Icons data); logos live in web/public/logos (monochrome).
BRAND_COLOR = {
    "amazon": "#FF9900", "flipkart": "#2874F0", "linkedin": "#0A66C2", "slack": "#4A154B", "github": "#181717",
    "gmail": "#EA4335", "google": "#4285F4", "googlecalendar": "#4285F4", "googlechrome": "#4285F4",
    "googlemaps": "#4285F4", "googlepay": "#4285F4", "groww": "#00D09C", "instagram": "#FF0069", "netflix": "#E50914",
    "notion": "#000000", "paytm": "#20336B", "phonepe": "#5F259F", "spotify": "#1ED760", "swiggy": "#FC8019",
    "telegram": "#26A5E4", "uber": "#000000", "whatsapp": "#25D366", "x": "#000000", "youtube": "#FF0000", "zomato": "#E23744",
}
LOGO_EXT = {"groww": "ico"}
APPROVAL_BRAND = (("trade.groww", "groww"), ("message.whatsapp", "whatsapp"), ("message.email", "gmail"))


def style(brand: str) -> dict:
    """{"color", "logo"} for a brand key. `logo` is a URL served by the backend, or None for neutral (non-brand) icons."""
    from .config import REPO_DIR
    ext = LOGO_EXT.get(brand, "svg")
    have = (REPO_DIR / "web" / "public" / "logos" / f"{brand}.{ext}").is_file()
    return {"color": BRAND_COLOR.get(brand, "#0a0a0a"), "logo": f"/app2/logos/{brand}.{ext}" if have else None}


def approval_brand(action_type: str, title: str = "") -> str | None:
    action = (action_type or "").lower()
    for prefix, brand in APPROVAL_BRAND:
        if action.startswith(prefix):
            return brand
    return "groww" if "groww" in (title or "").lower() else None


ROLE_BRAND = {"memory": "unequal", "research": "web", "browser": "googlechrome", "webjob": "web", "phone": "phone",
              "document": "agents", "email": "gmail", "comms": "gmail", "reminder": "googlecalendar"}
ROLE_LABEL = {"memory": "Memory", "research": "Research", "browser": "Browser", "webjob": "Web job", "phone": "Phone",
              "document": "Document", "email": "Email", "comms": "Message", "reminder": "Reminder"}


def agent_info(role: str, title: str = "", instruction: str = "") -> dict:
    """The team agents (planner/supervisor) shown next to tool steps: same brand lights, role name as the label."""
    brand = ROLE_BRAND.get(role, "agents")
    text = f"{title} {instruction}".lower()
    if role == "comms" and "whatsapp" in text:
        brand = "whatsapp"
    return {"role": role, "role_label": ROLE_LABEL.get(role, role.capitalize()), "brand": brand, **style(brand)}


def _site(url: str) -> str:
    return (urlsplit(url or "").hostname or "").removeprefix("www.")


def _brand_from_args(args: dict) -> str | None:
    app = str(args.get("app") or "").strip().lower()
    if app in APP_BRAND:
        return APP_BRAND[app]
    ch = str(args.get("channel") or "").strip().lower()
    if ch in CHANNEL_BRAND:
        return CHANNEL_BRAND[ch]
    site = _site(str(args.get("url") or ""))
    return next((b for d, b in DOMAIN_BRAND.items() if site == d or site.endswith("." + d)), None)


def step_info(tool: str, args: dict | None) -> dict:
    args = args if isinstance(args, dict) else {}
    template, brand = TOOLS.get(tool, (tool.replace("_", " ").capitalize(), None))
    fill = {"who": args.get("who") or "them", "app": str(args.get("app") or "the app").strip() or "the app",
            "site": _site(str(args.get("url") or "")) or "a page", "device": args.get("device") or "device"}
    try:
        label = template.format(**fill)
    except (KeyError, IndexError):
        label = template
    return {"label": label, "brand": brand or _brand_from_args(args) or "unequal"}


def activity(events: list[dict]) -> list[dict]:
    """Pair mcp.call with its mcp.result (first-in first-out per tool) into display steps, oldest first."""
    steps: list[dict] = []
    open_by_tool: dict[str, list[dict]] = {}
    for e in events:
        d = e.get("data") or {}
        if e["type"] == "mcp.call":
            info = step_info(d.get("tool", ""), d.get("args") or {})
            step = {"id": e["seq"], "tool": d.get("tool"), **info, **style(info["brand"]), "status": "running", "ms": None, "ts": e["ts"]}
            steps.append(step)
            open_by_tool.setdefault(d.get("tool", ""), []).append(step)
        elif e["type"] == "mcp.result":
            queue = open_by_tool.get(d.get("tool", ""))
            if queue:
                step = queue.pop(0)
                step["status"] = "ok" if d.get("ok") else "failed"
                step["ms"] = d.get("ms")
    return steps


_UNSAFE = re.compile(r"[^\w\s\-.,:'’&/()@₹+%]")


def clean(label: str) -> str:
    return _UNSAFE.sub("", label)[:90]
