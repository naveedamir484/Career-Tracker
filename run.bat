@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

echo ===================================================
echo        Career Tracker - Setup ^& Launcher
echo ===================================================
echo.

:: 1. Check Python installation
where python >nul 2>nul
if %errorlevel% neq 0 (
    echo [ERROR] Python is not installed or not in PATH! Please install Python 3.11+.
    pause
    exit /b
)

:: 2. Check Node.js installation
where npm >nul 2>nul
if %errorlevel% neq 0 (
    echo [ERROR] Node.js ^(npm^) is not installed or not in PATH! Please install Node 18+.
    pause
    exit /b
)

:: 3. Setup Python Virtual Environment
if not exist ".venv\" (
    echo [SETUP] First time run detected. Creating Python virtual environment...
    python -m venv .venv
    echo [SETUP] Installing Python dependencies...
    call .venv\Scripts\activate
    pip install -e ".[dev]" fastapi uvicorn chroma-hnswlib
) else (
    call .venv\Scripts\activate
)

:: 4. Setup Frontend Node Modules
if not exist "frontend\node_modules\" (
    echo [SETUP] Installing Frontend dependencies...
    cd frontend
    call npm install
    cd ..
)

:: 5. Setup Environment Variables
if not exist ".env" (
    if exist ".env.example" (
        echo [SETUP] Creating default .env file...
        copy .env.example .env >nul
        echo [WARNING] Please open the .env file and add your OPENAI_API_KEY!
    )
)

:: 6. Launch Servers
echo.
echo Starting Career Tracker...
echo Streaming both Backend and Frontend logs to this terminal...
echo.

call npx -y concurrently -n "BACKEND,FRONTEND" -c "cyan,magenta" ".venv\Scripts\python.exe -m uvicorn api:app --reload --port 8000" "cd frontend && npm run dev"

pause
