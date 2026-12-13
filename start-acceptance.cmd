@echo off
setlocal
cd /d "%~dp0"
uv run --locked python -m acceptance_agent serve --open
if errorlevel 1 pause
