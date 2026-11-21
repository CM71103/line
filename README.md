# Unequal AI

**Your unfair advantage, in your language.** A voice-first personal AI agent for Indian Android users: speak
Telugu, Hindi or English (code-mixed), and a team of agents gets it done — with your approval.

## What it does
- **Voice for India** — Sarvam Saaras STT biased with *your* contacts, then an Indian-name harness
  ([backend/app/names.py](backend/app/names.py)) that fixes misheard names ("and kit" → Ankit), reads Telugu/Hindi
  script names, strips case markers/honorifics ("రాజ్‌కి", "Priya garu") and **flags ambiguity instead of guessing**
  (two Rajs → "which Raj?"). Replies spoken back with Sarvam Bulbul.
- **Supervisor + parallel agents** ([backend/app/supervisor.py](backend/app/supervisor.py)) — plans a dependency graph and
  runs Memory, Research, Computer (real browser), Inbox, Document (.pptx), Messaging (email) and Reminder agents
  concurrently; failures never erase other results; nothing is invented.
- **Placeholders & approvals outside the model** — when an agent can't decide (which person? missing email? subject?)
  it asks you with tappable choices; every send/pay/submit waits for explicit approval with an editable preview.
- **Personal context** — contacts, bill/delivery SMS (OTPs dropped), call log, notifications, shared images, email.
- **Watch it work** — live agent cards, browser screenshots per step (or AWS AgentCore live view), audit trail.

## Run it
```bash
# backend
cd backend
python -m venv .venv && .venv/Scripts/pip install -r requirements.txt && .venv/Scripts/python -m playwright install chromium
cp ../.env.example ../.env   # add AWS/Bedrock, OpenAI, Sarvam, email keys
.venv/Scripts/python -m app.main          # http://<laptop-ip>:8080  (docs at /docs, demo tracker at /demo/tracker)

# Android (JDK 17 + Android SDK)
cd android && ./gradlew assembleDebug     # app/build/outputs/apk/debug/app-debug.apk
adb install -r app/build/outputs/apk/debug/app-debug.apk
# In the app: Settings → server URL = http://<laptop-ip>:8080
```

## Tests & benchmark
```bash
cd backend
.venv/Scripts/python -m pytest -q tests/           # E2E multi-agent flow (scripted LLM) + name harness
.venv/Scripts/python eval/run_benchmark.py          # same recordings: base Saaras vs +keyterms vs Unequal harness
```
Record the 25 lines in [backend/eval/SCRIPT.md](backend/eval/SCRIPT.md) into `backend/eval/clips/` first.

## Architecture
Android (Kotlin/Compose) ⇄ REST + WebSocket ⇄ FastAPI supervisor (asyncio DAG) → agents → tools
(Playwright / AgentCore Browser, web search, SMTP/IMAP, python-pptx) · SQLite memory with entity resolution ·
Claude on Amazon Bedrock (Anthropic SDK, Mantle) with OpenAI / OpenAI-compatible fallback · Sarvam for Indic speech.

## Backlog
Phone agent (Droidrun / in-app accessibility, Agent-VScreen headless), on-device Desert Ant models (Clear denoise,
Uhm semantic end-of-speech, Ear language ID, Redact PII), real calls via SIP, mascot/avatar, memory fact versioning.
