@echo off
setlocal
cd /d "%~dp0"
uv sync --locked --python 3.12
if errorlevel 1 goto failed
uv run --locked playwright install chromium
if errorlevel 1 echo Chromium download failed. The system Microsoft Edge will be used if it is installed.
uv run --locked python -m acceptance_agent doctor
if errorlevel 1 goto failed
if not exist ".swarm-venv\Scripts\python.exe" uv venv --python 3.12 .swarm-venv
if errorlevel 1 goto failed
uv pip install --python ".swarm-venv\Scripts\python.exe" --prerelease=allow workswarm==0.2.9
if errorlevel 1 goto failed
".swarm-venv\Scripts\python.exe" -X utf8 tools\setup_jiuwenswarm.py
if errorlevel 1 goto failed
".swarm-venv\Scripts\python.exe" -X utf8 tools\web_mcp.py
if errorlevel 1 goto failed
echo Ready. Run start-jiuwenswarm.cmd.
pause
exit /b 0
:failed
echo Installation did not finish. Review the message above.
pause
exit /b 1
