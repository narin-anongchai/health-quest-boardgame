@echo off
chcp 65001 >nul
title Health Quest - Grade 9 English Real-time Board Game
echo ============================================================
echo   Health Quest: What's the Matter? (English M.3 Board Game)
echo ============================================================
echo.
if not exist ".venv\Scripts\python.exe" (
    echo [1/2] Creating Python virtual environment...
    python -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
)
echo [OK] Starting real-time game server on port 8000...
echo.
echo Open on this computer: http://localhost:8000
echo Students on the same Wi-Fi can open the LAN URL shown in the app!
echo Press Ctrl+C to stop the server.
echo.
start "" "http://localhost:8000"
.\.venv\Scripts\python.exe -m uvicorn server.main:app --host 0.0.0.0 --port 8000
pause
