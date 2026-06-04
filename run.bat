@echo off
cd /d "%~dp0"

echo Starting Career Tracker...
echo Streaming both Backend and Frontend logs to this terminal...

npx -y concurrently -n "BACKEND,FRONTEND" -c "cyan,magenta" "call .venv\Scripts\activate && uvicorn api:app --reload --port 8000" "cd frontend && npm run dev"

pause
