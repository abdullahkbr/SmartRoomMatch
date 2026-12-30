@echo off
title RoomFit Backend
echo ==========================================
echo   RoomFit Backend
echo   http://127.0.0.1:8000
echo   API Docs: http://127.0.0.1:8000/docs
echo ==========================================
echo.

:: (venv is used directly below: its activate.bat and .exe launchers point at an old path)

:: Copy .env.example to .env if it doesn't exist yet
if not exist .env (
    copy .env.example .env
    echo Created .env from .env.example — add your GEMINI_API_KEY if needed.
    echo.
)

:: Run the server
venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
