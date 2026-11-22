# Unequal AI: a peer-to-peer agent harness

**Unequal runs one private agent whose peers are your own devices.** Your phone, your PC and any laptop you add are equal peers of the same agent:
each can ask it things, and the agent can act on each of them, because they are the devices you are already signed in on. Inside the harness a
supervisor plans a team of role agents (agent to agent) that work in parallel. Scan one QR and a new device joins the same agent and the same memory.

Built solo for the **Equal AI BUILDERS '26** hackathon. It speaks Telugu, Hindi and English (mixed in one sentence), remembers the user, reads mail and
the news, keeps reminders, and **asks before anything that sends a message or moves money.**

> Live demo: https://44-243-106-87.sslip.io &nbsp;|&nbsp; Pitch deck: [docs/Unequal.pptx](docs/Unequal.pptx) &nbsp;|&nbsp; Deeper module map: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)

## Why it is different

Most computer-using agents rent you a cloud machine (a VM) and log in to your accounts inside it. Unequal goes the other way.

| | VM-based agents | Unequal |
|---|---|---|
| Where it works | a cloud VM it rents | the devices you already own (phone, PC) |
| Logins | a fresh login and logout inside the VM for every site | none: you are already signed in |
| Your data | in someone else's machine | on your devices and your own server |
| Adding a device | a new VM session | scan one QR; it joins the same agent and memory |
| Models | whatever the vendor runs | an API or your own server, per part (see Engines) |
| Risky actions | varies | sends and payments wait for your explicit Yes, enforced in code |

"Peer to peer" here means every device is an equal endpoint of one agent. Traffic goes through the harness server you host (your PC or a cloud VM),
not a decentralised mesh. A network of many people's agents talking to each other is the roadmap, not something built today.

## What it does

- **Peers, any number:** the home page (`/`) shows a QR. A phone, a second phone or a laptop scans it and joins. Every tester can also get a private copy (own link, own empty data).
- **Notification surfaces:** "The Line", an always-on-top bar on the PC; a floating head on Android (hold 3 seconds: it buzzes, glows, says hello and listens; tap to mute); the web app; a live voice call.
- **Voice in three languages:** Sarvam speech-to-text and text-to-speech, a language lock so the reply follows the language of the current message, and Telugu and Hindi number words understood (aidu vandalu = 500).
- **A visible harness:** every step shows with the site's own logo; a supervisor runs up to three role agents (memory, research, browser, web job, phone, document, email, comms, reminder) in parallel.
- **Human in the loop:** when something is missing or ambiguous the agent calls `ask_user` and shows 2 to 3 tap-able options, or asks one short question. It never invents a name, place or amount. Playing a video shows the top results and plays only the one you pick. Places "near me" ask for your area, because Unequal never stores or detects your location.
- **Memory and profile:** facts you tell it, calendar, conversation summaries, and a profile (name, what to call you, city, work). It updates by itself, on demand, or on a schedule; edits supersede old facts and keep history.
- **Reminders and scheduled tasks:** by hand or by voice ("remind me in 10 minutes", "move it to 25"); a scheduled task is run by the agent at its time.
- **Tools over MCP (about 45):** mail (read; send with approval), web and news search with the source sites named, Groww (portfolio and market; orders gated), Google Calendar by private iCal address, phone control, PC browser.
- **Engines of your choice:** the language model can point at an API or any OpenAI-compatible server (for example Qwen on vLLM). Settings shows each part and what is self-hosted only.

## Architecture

```
 phone app + floating head ─┐
 PC bar (The Line) ─────────┼──►  HARNESS (FastAPI, one process you host)
 web app / live voice ──────┘        │
                                     ├─ router        rules, ~1 ms, no model: "open YouTube", "cancel", greetings
                                     ├─ agent loop    one tool-calling loop over the MCP tools; the model decides WHAT,
                                     │                plain code decides HOW (schema-validated arguments, retries only
                                     │                for read-only tools, loop/step/time limits, placeholder guard)
                                     ├─ supervisor    plans a DAG of role agents, max 3 at once
                                     ├─ approvals     futures only the user's tap resolves; silence = cancel
                                     ├─ policy        recipient rules, memory quarantine of injected text, Groww gates
                                     ├─ memory        SQLite + full-text + embeddings; two-speed consolidation
                                     └─ devices       who is online; "Act on PC | Phone" decides where tools run
                                          │
              ┌───────────────────────────┴───────────────────────────┐
         API services                                          your own machines
   OpenAI · Sarvam · Tavily · Groww · Gmail                 phone hands (Android accessibility) · PC browser
```

**One request:** `POST /api/v1/tasks` (every surface uses it) → router (certain commands) or the agent loop → tools in parallel → an approval card if the action sends or pays → the answer is spoken and the steps are shown. If the server restarts, safe interrupted tasks resume once; anything that had side effects is never repeated.

**Where it runs:** the same code runs on your PC (local) or on a cloud VM (`deploy/`). A hosted server cannot reach a PC on its own, so The Line, running on the PC, checks in with it and receives "open this link" commands.

## Repository layout

| Path | What |
|---|---|
| `backend/app/` | the harness: `agent.py`, `router.py`, `supervisor.py`, `approvals.py`, `policy.py`, `memory.py`, `mcp_tools.py` + `tools_ext.py` (tools), `voice.py`, `devices.py`, `schedules.py`, `pair.py` (home page and QR), `profile.py`, `clients.py` |
| `backend/voice_agent.py` | LiveKit live-voice worker (own venv, run with `start`) |
| `backend/tests/` | pytest suite (152 tests); every credential is blanked and the database is temporary |
| `backend/eval/` | evals: memory, red-team, intent routing, agent decisions |
| `web/` | React app (Vite) built to `web/dist`, served at `/app2/` |
| `desktop/` | "The Line" PC bar (pywebview) and `line_cloud.ps1` to point it at a cloud copy |
| `android/` | Kotlin app: WebView + native bridge, floating head, phone hands |
| `deploy/` | AWS Docker stacks: `publish.py` (deploy, HTTPS with `--domain`, per-person copies with `--tester`) |
| `docs/` | architecture and module map, pitch deck |

## Run it

**Local (Windows):**
```bat
cd backend
python -m venv .venv && .venv\Scripts\pip install -r requirements.txt
copy ..\.env.example ..\.env          :: add your own keys; .env is never committed
.venv\Scripts\python -m app.main      :: http://127.0.0.1:8080
cd ..\web && npm install && npm run build   :: the app, served by the backend at /app2/
start_unequal.bat                     :: LiveKit, backend, voice agent and The Line together
```
Open `http://<your-pc-ip>:8080/`: the home page shows the QR for your phone.

**Android:** `cd android && gradlew assembleDebug` (the backend also serves the APK at `/download/unequal.apk`).

**Cloud (AWS EC2):** `python deploy/publish.py --host <ip> --domain <ip-with-dashes>.sslip.io` uploads and starts the stack with HTTPS. Add `--tester ravi` for a private copy for Ravi; `--rotate-token` signs every device out. The PC bar can connect to the cloud copy with `desktop/line_cloud.ps1`.

**Tests:** `cd backend && .venv\Scripts\python -m pytest -q tests`. Agent decision eval: `python -m eval.agent_eval`.

**Configuration (repo-root `.env`, gitignored):** `OPENAI_API_KEY`, `SARVAM_API_KEY`, `TAVILY_API_KEY`, `EMAIL_ADDRESS` + `EMAIL_APP_PASSWORD`, optional `GROWW_API_KEY` / `GROWW_API_SECRET` (`GROWW_ORDERS_ENABLED=0` by default), `CALENDAR_ICS_URL`, `APP_TOKEN` (protects a hosted server). See `.env.example`.

## Engines: API or self-hosted

| Part | Runs today | Can also run on |
|---|---|---|
| Language model | OpenAI | AWS Bedrock; any OpenAI-compatible server such as vLLM (`COMPAT_BASE_URL`) |
| Speech to text, text to speech | Sarvam | OpenAI; self-hosted speech and an end-to-end voice model are planned (they need a GPU server) |
| Memory | local SQLite with on-device embeddings | Postgres (staging); always self-hosted |
| Browser use | the PC's own Chromium | AWS AgentCore (managed); always runs on your own machine |
| Phone and PC control | Android accessibility service; PC browser actions | mouse and keyboard control exists but is off |

## Safety rules (enforced in code, not in prompts)

- Reads are free. Anything that **sends a message or moves money waits for an explicit Yes**; silence cancels. Groww orders are off by default, value-capped and approval-gated.
- The agent never invents values: placeholders such as `<name>` or `example.com` in a tool call are blocked and turned into a question to the user.
- Text from mail or web pages is untrusted data and is quarantined if it looks like an instruction.
- Privacy defaults: SMS and call-log sync off; location is never stored or detected; accessibility control is the user's choice.
- A hosted server is protected by an access token; the home page QR never contains it. The You page lists every device that used the token.
- Tests never touch real accounts or the real database.

## Status and honest limits

**Working and tested:** the harness, live steps with logos, language lock, reminders and scheduled tasks, memory and profile, mail, Tavily news, Groww reads, restart recovery, QR pairing, per-person copies, the floating head, the PC bar, HTTPS deploy on AWS.

**Not done:** self-hosted speech and models (no GPU in the project's cloud account), per-user accounts inside one copy (testers get separate copies instead), Google Calendar editing (read-only), a PC access token on the local server, agent-to-agent traffic *between different people's* agents, and Groww live prices (needs live-data access on the API plan).

**Latency (one measured request, 8 s):** model decides 1.8 s, two tools in parallel 3.0 s, answer 3.0 s. Live voice: about 7 to 8 s from end of speech to first audio.

## Working notes (for contributors and coding agents)

- Several editors can work in this tree at once: re-read a file before editing it, commit often, do not revert changes you did not make.
- On Windows with Git Bash, write multi-line Python to a file instead of a `python - <<EOF` heredoc with quotes; many files are CRLF, so edit with the editor tool.
- After backend edits restart the backend (and the voice agent for `voice_agent.py`, `voice.py`, `lang.py`). Restarting is safe (restart recovery) but ends a live call.
- UI: monochrome white, Newsreader and Hanken Grotesk, no emojis. Email, not WhatsApp (WhatsApp is a `wa.me` hand-off).
- Never put keys in chat, code, logs or commits. Zomato's official MCP forbids third-party apps: do not integrate it.
