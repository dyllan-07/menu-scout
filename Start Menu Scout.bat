@echo off
rem Double-click to start Menu Scout (Windows). The first run sets things up (a few minutes).
cd /d "%~dp0"
where python >nul 2>nul || (echo Python 3 is needed: https://www.python.org/downloads/ & pause & exit /b 1)
if not exist .venv (
  echo First run: setting up, this takes a few minutes...
  python -m venv .venv && .venv\Scripts\pip install -q -r requirements.txt playwright && .venv\Scripts\python -m playwright install chromium || (echo Setup failed & pause & exit /b 1)
)
.venv\Scripts\python menu_scout.py
