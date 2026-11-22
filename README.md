# Unequal AI

**Your unfair advantage, in your language.** A voice-first personal agent for one person with a phone and a PC. Speak
Telugu, Hindi or English (mixed). It remembers you, acts on your devices, reads mail and news, keeps reminders, and
**asks before anything that sends a message or moves money.** Built for the Equal AI BUILDERS '26 hackathon.

## What it does
- **Voice in three Indian languages.** Sarvam speech-to-text and text-to-speech, a language lock so Telugu does not drift into another
  language, and a wake phrase ("Hey Friday") so it only acts on speech meant for it.
- **Acts on your devices.** Opens sites and plays videos on the PC, drives apps on your Android phone, and has an "Act on PC | Phone" switch.
- **Parallel work with visible progress.** Ask three things in one sentence; the bar and the app show each step with the service's logo.
- **Approvals outside the model.** Messages and Groww orders wait for your tap. Silence cancels.
- **Memory.** Facts you tell it, calendar, and conversation summaries; ask it in the You page or by voice.
- **Reminders and scheduled tasks.** By hand (Activity page) or by voice; a task is run by the agent at the time.
- **Mail, news and the web.** Gmail (read, and send with approval), Tavily search and news, Google Calendar by private iCal address.
- **Groww (read, and orders with approval)** once you add your keys. Orders are off by default.

## Run it (Windows)
```bat
:: backend  (http://127.0.0.1:8080, the app is at /app2/)
cd backend
python -m venv .venv && .venv\Scripts\pip install -r requirements.txt
copy ..\.env.example ..\.env            :: then add your own keys; never commit .env
.venv\Scripts\python -m app.main

:: web app (served by the backend after a build)
cd web && npm install && npm run build

:: notification bar, live voice, LiveKit: start_unequal.bat starts everything
```
Settings come from the repo-root `.env`. Keys: OpenAI (LLM), Sarvam (speech), Tavily (search), Gmail app password, optional Groww and
a Google Calendar iCal address. See [.env.example](.env.example).

## Tests
```bat
cd backend
.venv\Scripts\python -m pytest -q tests
```
Tests run on a temporary database with every credential blanked.

## Layout
| Path | What |
|---|---|
| [backend/](backend) | FastAPI backend: agent, tools (MCP), memory, voice, devices, scheduling |
| [web/](web) | React app served at `/app2/` |
| [desktop/](desktop) | "The Line", the always-on-top notification bar |
| [android/](android) | Kotlin app (WebView + native bridge) |
| [deploy/](deploy) | AWS Docker stacks |
| [docs/](docs) | [Architecture and module map](docs/ARCHITECTURE.md) |

Read [AGENTS.md](AGENTS.md) for the working notes (run commands, gotchas, what is verified and what is not).
