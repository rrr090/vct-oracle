@echo off
rem Double-click after update.bat: puts the newest page online.
cd /d "%~dp0"
uv run python publish.py || echo Something went wrong: read the message above.
pause
