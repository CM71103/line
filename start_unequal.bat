@echo off
title Unequal AI launcher
rem Starts everything locally: LiveKit OSS server, backend (API + MCP tools), live voice agent, and The Line overlay.
cd /d "%~dp0"

echo [1/4] LiveKit server (self-hosted, dev keys)...
start "LiveKit" cmd /k "tools\livekit\livekit-server.exe --dev --bind 0.0.0.0"

echo [2/4] Unequal backend on http://localhost:8080 ...
start "Unequal backend" cmd /k "cd backend && .venv\Scripts\python -m app.main"
timeout /t 6 /nobreak >nul

echo [3/4] Live voice agent...
start "Unequal voice" cmd /k "cd backend && .venv-voice\Scripts\python voice_agent.py dev"

echo [4/4] The Line (desktop overlay)...
start "The Line" cmd /c "desktop\.venv\Scripts\python desktop\the_line.py"

echo.
echo Unequal is starting. Ctrl+Space anywhere to talk. Double-click the line to open the full app.
