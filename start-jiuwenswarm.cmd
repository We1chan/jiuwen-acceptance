@echo off
setlocal
cd /d "%~dp0"
if not exist ".swarm-venv\Scripts\python.exe" (
    echo Run install-jiuwenswarm.cmd first.
    pause
    exit /b 1
)
".swarm-venv\Scripts\python.exe" -X utf8 tools\start_jiuwenswarm.py
if errorlevel 1 pause
