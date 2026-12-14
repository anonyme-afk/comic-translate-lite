@echo off
rem Opens the AI provider settings (API key, model, base URL, test connection).
setlocal
set "PYTHON=python"
set "HERE=%~dp0"

"%PYTHON%" "%HERE%ct_launcher.py" --configure %*
if errorlevel 1 pause
endlocal
