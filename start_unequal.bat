@echo off
title Unequal AI launcher
rem Starts everything locally: LiveKit OSS server, backend (API + MCP tools), CopilotKit runtime, live voice agent, The Line.
cd /d "%~dp0"

echo [1/5] LiveKit server (self-hosted, dev keys)...
start "LiveKit" cmd /k "tools\livekit\livekit-server.exe --dev --bind 0.0.0.0"

echo [2/5] Unequal backend on http://localhost:8080 ...
start "Unequal backend" cmd /k "cd backend && .venv\Scripts\python -m app.main"
timeout /t 6 /nobreak >nul

echo [3/5] CopilotKit runtime (bridge for the new Talk screen)...
if not exist web\dist\index.html (
  echo     building the web app once...
  pushd web && call npm install --no-audit --no-fund && call npm run build && popd
)
start "CopilotKit runtime" cmd /k "cd web && node runtime\server.mjs"

echo [4/5] Live voice agent...
start "Unequal voice" cmd /k "cd backend && .venv-voice\Scripts\python voice_agent.py dev"

echo [5/5] The Line (desktop overlay)...
start "The Line" cmd /c "desktop\.venv\Scripts\python desktop\the_line.py"

echo.
echo Unequal is starting. Open http://localhost:8080/app  |  Ctrl+Space anywhere to talk. Double-click the line to open the full app.
