# AGENTS.md — Unequal AI (read this first)

Unequal is a voice-first personal agent for one Indian user (Telugu/Hindi/English, mixed) with a phone and a PC.
It remembers them, acts on both devices, browses, reads email/news, and asks before anything that sends or moves money.
Built for the Equal AI BUILDERS '26 hackathon. **Code freeze: Sunday 2026-11-22, 2 PM IST.** Solo builder; all code was
written during the event (open-source libraries are fine). Do not copy code from the user's old `ultron` repo.

## Layout
| Path | What |
|---|---|
| `backend/app/` | FastAPI backend: harness, memory, MCP tools, voice, devices (Python 3.11, `backend/.venv`) |
| `backend/voice_agent.py` | LiveKit live-voice worker (own venv `backend/.venv-voice`, run with `start`, not `dev`) |
| `backend/tests/` | pytest suite (89 tests). `conftest.py` isolates everything (see Safety) |
| `backend/eval/` | evals: memory, red-team, intent, agent decisions (`python -m eval.agent_eval`) |
| `web/` | React app (Vite) → built to `web/dist`, served by the backend at `/app2/` (`/app` redirects there) |
| `web/runtime/` | CopilotKit Node runtime. **Not used by the UI any more** (UI is plain React + REST polling); `/api/v1/agui` and `/copilotkit` proxy remain, can be deleted |
| `desktop/the_line.py` | "The Line": always-on-top pywebview bar that loads `/overlay` (`backend/app/static/overlay.html`) |
| `android/` | Kotlin app: a WebView of `/app2/?native=1` + native bridge (mic, phone hands, sync). Debug APK |
| `deploy/` | AWS EC2 compose stack (Oregon only; event account denies other regions). Unused day to day |
| `start_unequal.bat` | starts LiveKit, backend, CopilotKit runtime, voice agent, The Line |

## Run (Windows)
Backend `:8080` (`cd backend && .venv\Scripts\python -m app.main`), LiveKit `:7880` (`tools\livekit\livekit-server.exe --dev --bind 0.0.0.0`),
voice agent (`.venv-voice\Scripts\python voice_agent.py start`), web build (`cd web && npm run build`), tests
(`cd backend && .venv\Scripts\python -m pytest -q tests`). Settings come from the repo-root `.env` (gitignored; **never print or commit it**).
LLM = OpenAI (`gpt-6-luna`), STT/TTS = Sarvam (`saaras:v4` codemix, `bulbul:v4-flash`), news/web = Tavily, mail = Gmail IMAP/SMTP app password.

## The harness (how one request flows)
1. **Entry**: `POST /api/v1/tasks` → `main._run_task` → `router.handle`. Every surface (web, bar, phone, voice) goes through this.
2. **Fast path** (`router._is_fast`): rule-based intent (`intent.py`, ~1 ms) handles *certain* commands ("open YouTube", "cancel", greetings) with no model.
3. **Agent** (`agent.py`): everything else is ONE tool-calling loop over the MCP tools (`mcp_tools.py` + `tools_ext.py`, ~35 tools).
   The model decides *what*; plain code decides *how*: arguments are JSON-schema validated before a call, failures follow a fixed policy
   (retry only read-only tools, never repeat a side effect, loop/step/time limits), tools marked read-only via MCP `readOnlyHint`.
   Context is layered and budgeted (`context.py`): user model, devices, people, memories, pending work, session. Language lock: `lang.py`.
4. **Big jobs**: the `run_task` tool → `supervisor.py` plans a DAG of role agents (memory, research, browser, webjob, phone, document, email, comms, reminder),
   max 3 at once, dependency safety net in `validate_plan`. **Approvals** (`approvals.py`) are futures only the user's tap resolves.
5. **Safety in code, not prompts**: `policy.py` (recipient rules), memory quarantine of injected text, Groww orders gated (`groww.py`).
6. **Restart recovery** (`recover.py`): safe interrupted tasks resume once; anything that had side effects is never repeated.
7. **Memory** is two-speed (`consolidate.py`): nothing embeds during a live call (`embeddings.live()`); after the call: batch index, one extraction pass, summary, then act on commitments.
8. **UI feed**: `GET /api/v1/session/activity` returns tool steps, team agents and *all* pending approvals, each with label + logo + brand color (`brands.py`, `logos.py`).
   Web (`web/src/Steps.jsx`, `activity.js`) and the bar (`overlay.html`) both render it. Logos: local Simple Icons in `web/public/logos`, any site's own favicon fetched once by the server, else a letter tile.

### Measured (one real request, 8.1 s): model decides 1.8 s → two tools in parallel 3.0 s (Tavily-bound) → model writes answer 3.0 s.
Voice (LiveKit call): ~7–8 s from end of speech to first audio (STT ~2 s, LLM ~1–2 s, TTS first byte ~1.4–2 s). The PC's internet runs through the phone's hotspot.
Levers not yet done: stream the final answer; shorten tool output fed back to the model; smaller model for phrasing; streaming TTS.

## Safety rules (do not weaken)
- Reads are free. **Anything that sends or moves money waits for an explicit Yes** (bar or app); silence = cancel. Groww: value cap, validation, master switch (`GROWW_ORDERS_ENABLED`).
- **Tests must never touch real accounts or the real database**: `backend/tests/conftest.py` blanks every credential and forces a temp `DATA_DIR`.
  (History: a test once sent 3 real emails from the user's Gmail, and `seed.seed(force=True)` once replaced their data with demo data. `seed.py` now refuses real databases.)
- Never put keys in chat, code, logs or commits. The user edits `.env` themselves. Don't scan or install global tools on their machine without asking.
- Zomato's official MCP forbids third-party apps and whitelists redirects: do not integrate it or work around the whitelist.

## Conventions / gotchas
- Git Bash + Windows: multi-line `python - <<EOF` heredocs with quotes sometimes break; write scripts to files. Many files are CRLF; edit with the Edit tool.
- **Several editors work in this tree at once** (Claude Code, Codex). Re-read a file before editing; commit often; don't revert changes you didn't make.
- After backend edits restart the backend (and the voice agent for `voice_agent.py`/`voice.py`/`lang.py`). Restarting is safe now (recovery) but kills live calls.
- UI is monochrome white, Newsreader + Hanken Grotesk, no emojis, no mascot, no Ollama, no Electron. Email, not WhatsApp, for now (WhatsApp = `wa.me` hand-off).
- Phone: `adb` needs USB debugging **and** Samsung Auto Blocker off; the WebView is cache-busted (`LOAD_NO_CACHE`). APK at `android/app/build/outputs/apk/debug`, also served at `/download/unequal.apk`.
- Mode switch (Web app | The Line) is locked during a live call; hidden in the phone app. Trace/Evals pages are hidden on phone.

## Status (2026-11-22)
Working and tested: agent harness + eval (16 cases, 100% first-step accuracy/consistency on gpt-5.4-nano; re-run on gpt-6-luna), live steps/logos (web + bar),
language lock, Groww (mock-tested; **needs the user's `GROWW_API_KEY/SECRET`**), Tavily news/page reading, restart recovery, DB retention, mail (IMAP+SMTP login verified).
**Not verified on a real device**: the phone app UI after the latest changes, phone-hands "play" on YouTube, the bar's approval card in the real pywebview window.
Open work, in order: (1) voice latency; (2) verify phone app + install updated APK; (3) restart The Line to load the new bar; (4) delete the classic `static/app.html`
(has "Atlas" demo mode) and unused CopilotKit runtime/AG-UI code after the user confirms "prime version"; (5) desktop control as an agent tool (decision pending, see below);
(6) Zomato demo via phone-hands (user decision pending); (7) held-out agent eval set (current 100% was tuned on the same cases).
Desktop: browser work on the PC works (visible: `open_on_laptop`, headless: `browse_in_background`, links). Mouse/keyboard control exists as `app/desktop.py` + `/desktop/control` but is OFF (`DESKTOP_CONTROL=0`) and **not an agent tool**.

## Added 2026-11-22 (morning)
- **Reminders and scheduled tasks** (`backend/app/schedules.py`, table `schedules`): kind `reminder` (tell the user) or `task` (run the instruction
  through the agent at the time, via `main._scheduled_run`). Added by hand on the web Activity page (`Scheduled`) or by voice via agent tools
  `add_reminder` / `schedule_task` / `list_schedules` / `cancel_schedule`. Runner `schedules.loop` ticks every 10 s and claims a firing before running it
  (never twice). Fired items emit `schedule.fired` (the bar shows + speaks it) and add an assistant turn (web feed). Repeats: daily, weekdays, weekly (IST).
- **Google Calendar without the phone** (`gcal.py`): the calendar's private iCal address in `.env` `CALENDAR_ICS_URL` (the user sets it), read live, cached 5 min,
  never copied into memory. Merged into `/api/v1/calendar` and the `my_calendar` tool.
- **Web app is hands-free** (`web/src/voice.js startConversation`): mic stays open, sentence sent on pause (WAV, Sarvam rejects WebM), talk-over stops speech.
  Same tuning constants as the bar (`overlay.html` MIN_LEVEL etc.). Android keeps its native mic.
- **Memory consolidation is incremental** (`consolidate.py`): one long session is processed in chunks by a timestamp watermark (`sessions.consolidated_at`).
- **Fast mail**: `email_client.latest(n)` (one fetch, reused IMAP session); the agent no longer sees the slow `summarize_inbox` tool.
- Speech text is cleaned before TTS (`textutil.speakable`); the bar shows the full answer in a dropdown (`#answer`), square-ish 12 px corners (`desktop/the_line.py RADIUS`).

## Added 2026-11-22 (later)
- Docs: [README.md](README.md) (what it is, how to run) and [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) (request flow, safety rules, module map from the code's docstrings).
- **Stage logging**: `clientlog.py`, `GET /api/v1/client-log`, `backend/data/client.log`; bar and web post `mic.*`, `speech.*`, `stt.*`, `wake.*`, `task.*`, `tts.*`.
- **Wake phrase** is fuzzy (`web/src/wake.js`, copied into `overlay.html`; keep both in sync). Ignored speech is shown to the user, not saved.
- **Speech**: no contact-name hints (the recognizer echoed them back as messages); silence is never sent for transcription; implausible transcripts are dropped.
- **Privacy defaults**: SMS and call-log sync OFF (`CONTEXT_SYNC_SMS/CALLS`), Groww orders OFF (`GROWW_ORDERS_ENABLED`). `groww_check.py` tests a Groww connection read-only.
- **Chats**: `/api/v1/chats` (new / open); the current chat and the "Act on" target are account-wide.
- **Not done**: PC access token (the PC backend has no `APP_TOKEN`, so anyone on the hotspot can open it), QR device pairing, per-user accounts, GPU hosting (AWS GPU quota is 0).
