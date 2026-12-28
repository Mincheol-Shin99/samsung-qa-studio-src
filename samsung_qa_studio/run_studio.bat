@echo off
chcp 65001 > nul
title Samsung QA Studio Loader

:: 1. Detect python executable
set "PY_EXE="
if exist "C:\Users\WW\Python311\python.exe" set "PY_EXE=C:\Users\WW\Python311\python.exe"
if exist "C:\Users\admin\Python311\python.exe" set "PY_EXE=C:\Users\admin\Python311\python.exe"
if "%PY_EXE%"=="" set "PY_EXE=python"

:: 2. Check if port 8899 is already listening
netstat -aon | findstr ":8899" | findstr "LISTENING" > nul
if errorlevel 1 (
    :: Server is not running, start it cleanly in background
    start /b "" "%PY_EXE%" -u "c:\Users\WW\.gemini\antigravity\scratch\samsung_qa_studio\app.py"
    timeout /t 2 /nobreak > nul
)

:: 3. Launch Native Standalone App Window (Chrome 1st, Edge fallback)
if exist "C:\Program Files\Google\Chrome\Application\chrome.exe" (
    start "" "C:\Program Files\Google\Chrome\Application\chrome.exe" --app="http://127.0.0.1:8899" --window-size=1550,960 --user-data-dir="%LOCALAPPDATA%\SamsungQAStudio\Profile"
) else if exist "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" (
    start "" "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" --app="http://127.0.0.1:8899" --window-size=1550,960 --user-data-dir="%LOCALAPPDATA%\SamsungQAStudio\Profile"
) else (
    start "" "http://127.0.0.1:8899"
)
exit
