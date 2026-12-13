@echo off
setlocal
cd /d "%~dp0"
if not exist ".swarm-venv\Scripts\python.exe" (
    echo Run install-jiuwenswarm.cmd before configuring DeepSeek.
    pause
    exit /b 1
)
".swarm-venv\Scripts\python.exe" -X utf8 tools\setup_jiuwenswarm.py --authenticate-gui
if errorlevel 1 pause
