<p align="center"><img src="desktop/assets/line.svg" alt="Line" width="88"></p>

# Line: say it, your PC does it

**Line is a voice agent for your Windows PC and your Android phone.** Say *"Hey Line, open YouTube, GitHub and Maps, and open the calculator"* and the windows open and arrange themselves in quarters in about two seconds. It runs on your own machine, works with the apps you are already signed in to, and asks before it sends or pays for anything.

<p align="center"><img src="docs/media/hero.gif" alt="Line opening YouTube, Premiere Pro and a calculator from one sentence" width="100%"></p>

<p align="center">
<a href="docs/media/line-demo-youtube-premiere-calculator.mp4"><b>Watch: play a video, edit, calculate (15 s)</b></a> &nbsp;·&nbsp;
<a href="docs/media/line-demo-calculator-first.mp4"><b>Watch: calculator first, then the rest (15 s)</b></a>
</p>

## Install in one step

**Let your coding agent do it** (Claude Code, Codex, Cursor, any agent that can run commands). Paste this:

> Clone https://github.com/PHANTOMTONYT/line and follow the section "If you are a coding agent asked to install Line" in AGENTS.md. Ask me for any key you need, never print keys, and tell me when Line is running.

**Or do it yourself** (Windows 10/11, Python 3.11+):

```bat
git clone https://github.com/PHANTOMTONYT/line
cd line
install.bat
```

It builds the environments, creates your settings file, puts a **Line** icon on your Desktop and starts Line. After that, double-click **Line** on the Desktop. You will see a small bar at the top right of your screen (or a round glowing orb, if you pick that in the app).

## What to say

| Say | What happens |
|---|---|
| *Hey Line, open YouTube, GitHub and Maps* | three windows open and tile into quarters |
| *open the calculator and search 30 plus 44* | the calculator opens and types it: **74** |
| *open 4 browsers, top left YouTube, top right GitHub, bottom left ChatGPT, bottom right Instagram* | four windows in exact quarters, each with its page |
| *move YouTube to the top right* | that window moves there (the one already there swaps places) |
| *open Premiere Pro* / *open CapCut* / *open camera* | opens the installed app, not a website |
| *search pizza on Maps* / *play lo-fi on YouTube* | opens the results |
| *open Zomato on my phone* | the same sentence can reach your Android phone |

Chain as many as you like in one breath: *"open YouTube, GitHub and Maps, open the calculator and search 30 plus 44, and open Zomato on my phone."* These commands are handled by plain rules, with no model call, so they take 2 to 4 seconds in total. Anything more open-ended ("summarise my mail", "remind me at 6") goes to the language model.

## Settings

Everything is optional; Line starts with every key blank.

| In `.env` | What it adds |
|---|---|
| `OPENAI_API_KEY` | open-ended requests, memory questions, research |
| `SARVAM_API_KEY` | speech in Telugu, Hindi and English (say "Hey Line", then the request) |
| `AGENT_MAX_CONCURRENCY=5` | how many agents work at once (default 5) |

Your phone: open the home page `http://localhost:8080/` on the PC, scan the QR with the phone and install the Android app from `/download/line.apk`.

## Privacy and safety

Line works on the devices you already own, so there is nothing to log in to again and your data stays on your machine and your own server. Anything that sends a message or moves money waits for your explicit Yes; silence cancels. Keys live only in `.env`, which is never committed.

## More

The full overview, architecture and developer notes are in [docs/OVERVIEW.md](docs/OVERVIEW.md) and [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Windows 11 is the supported PC; the Android app is optional.
