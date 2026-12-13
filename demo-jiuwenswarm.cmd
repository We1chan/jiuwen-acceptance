@echo off
setlocal
cd /d "%~dp0"
if not exist ".swarm-venv\Scripts\python.exe" (
    echo Run install-jiuwenswarm.cmd first.
    pause
    exit /b 1
)
".swarm-venv\Scripts\python.exe" -X utf8 tools\jiuwenswarm_demo.py
pause
