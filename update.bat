@echo off
rem Double-click: download new results, predict upcoming matches, rebuild and open the page.
cd /d "%~dp0"
uv run --env-file .env predict.py || goto problem
uv run python page.py || goto problem
start "" web\index.html
exit /b
:problem
echo.
echo Something went wrong: read the message above.
pause
