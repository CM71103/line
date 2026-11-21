from __future__ import annotations

from . import browser_agent, comms_agent, document_agent, memory_agent, reminder_agent, research_agent
from .base import Runner

# role -> (runner, description shown to the planner, safe to retry automatically)
REGISTRY: dict[str, tuple[Runner, str, bool]] = {
    "memory": (memory_agent.run,
               "Resolves people/organisations the user mentions to known contacts (asks the user if ambiguous) and "
               "retrieves relevant personal context: profile, past conversations, SMS/bill/call/notification facts.", True),
    "research": (research_agent.run,
                 "Searches the public web, reads sources and returns a cited summary. Read-only.", True),
    "browser": (browser_agent.run,
                "Operates a real visible web browser (laptop or cloud computer): opens sites/dashboards/trackers, "
                "navigates, reads and extracts information. Can fill forms; risky clicks need user approval.", False),
    "document": (document_agent.run,
                 "Creates a presentation (.pptx) and written report from other agents' results. Depends on them.", True),
    "comms": (comms_agent.run,
              "Drafts a WhatsApp/SMS/email message in the right language, resolves recipients, gets explicit approval "
              "and hands it off to the phone. Use for any 'send/share/tell X' request.", False),
    "reminder": (reminder_agent.run,
                 "Schedules reminders on the user's phone from due dates/times found by other agents.", False),
}
