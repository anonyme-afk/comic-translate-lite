@echo off
rem ============================================================
rem  Comic Translate - START
rem  Double-click this single file to use the app.
rem  It opens Comic Translate (built from the source in this
rem  folder). Configure your AI provider inside the app:
rem  Settings > AI Providers (key, model, API URL, test).
rem ============================================================
setlocal
set "HERE=%~dp0"
set "PROJECT=%HERE%.."

set "PYTHON=%PROJECT%\.venv\Scripts\python.exe"
if not exist "%PYTHON%" set "PYTHON=python"

"%PYTHON%" --version >nul 2>&1
if errorlevel 1 (
    echo.
    echo Python was not found.
    echo Install Python 3.10 or newer from https://www.python.org/downloads/
    echo and tick "Add python.exe to PATH" during the installation.
    echo.
    pause
    exit /b 1
)

cd /d "%PROJECT%"
"%PYTHON%" comic.py %*
if errorlevel 1 pause
endlocal
