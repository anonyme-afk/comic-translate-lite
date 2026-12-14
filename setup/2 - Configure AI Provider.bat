@echo off
rem ============================================================
rem  Comic Translate (custom) - CONFIGURE AI PROVIDER
rem  Opens the settings window: provider, API key, model id,
rem  API base URL and a real "Test connection" button.
rem  (The same settings are also available in-app with the AI button.)
rem ============================================================
setlocal
set "PYTHON=python"
set "HERE=%~dp0"
set "INJECTOR=%HERE%..\injector"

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

"%PYTHON%" "%INJECTOR%\ct_launcher.py" --configure %*
if errorlevel 1 pause
endlocal
