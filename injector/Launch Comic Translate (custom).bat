@echo off
rem Double-click launcher for Comic Translate + local AI provider proxy.
rem Requires Python 3.10+ on the PATH (or set PYTHON below).
setlocal
set "PYTHON=python"
set "HERE=%~dp0"

"%PYTHON%" "%HERE%ct_launcher.py" %*
if errorlevel 1 pause
endlocal
