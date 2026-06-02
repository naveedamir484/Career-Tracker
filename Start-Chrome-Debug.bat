@echo off
echo ===================================================
echo     Chrome Remote Debugging Launcher for AI Agent
echo ===================================================
echo.
echo 1. Forcefully closing all Chrome instances...
taskkill /F /IM chrome.exe /T >nul 2>&1
timeout /t 2 /nobreak >nul

echo 2. Locating Chrome...
set CHROME_PATH="C:\Program Files\Google\Chrome\Application\chrome.exe"
if exist %CHROME_PATH% goto LAUNCH

set CHROME_PATH="C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"
if exist %CHROME_PATH% goto LAUNCH

set CHROME_PATH="%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"
if exist %CHROME_PATH% goto LAUNCH

echo [ERROR] Chrome not found!
pause
exit /b

:LAUNCH
echo 3. Launching Chrome with remote debugging on port 9222...
start "" %CHROME_PATH% --remote-debugging-port=9222

echo.
echo ✅ DONE! Chrome has been launched. 
echo You can now run your test_agent.py script.
echo.
pause
