@echo off
rem Double-click before match day and leave the window open: records player positions during VCT matches.
cd /d "%~dp0"
uv run --env-file .env record.py
pause
