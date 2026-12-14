@echo off
rem ============================================================
rem  Comic Translate (custom) - START
rem  Double-click this file every time you want to use the app.
rem  It injects the changes if needed, starts the local relay,
rem  opens Comic Translate, then stops the relay on exit.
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

"%PYTHON%" "%INJECTOR%\ct_launcher.py" %*
if errorlevel 1 pause
endlocal
