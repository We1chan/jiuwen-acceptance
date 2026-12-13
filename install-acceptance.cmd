@echo off
setlocal
cd /d "%~dp0"
where uv >nul 2>&1
if errorlevel 1 (
    echo Please install uv first: https://docs.astral.sh/uv/getting-started/installation/
    pause
    exit /b 1
)
uv sync --locked --python 3.12
if errorlevel 1 goto failed
uv run --locked playwright install chromium
if errorlevel 1 echo Chromium download failed. The system Microsoft Edge will be used if it is installed.
uv run --locked python -m acceptance_agent doctor
if errorlevel 1 goto failed
echo.
echo Ready. Run start-acceptance.cmd to launch the workbench.
pause
exit /b 0
:failed
echo Installation did not finish. Review the message above.
pause
exit /b 1
