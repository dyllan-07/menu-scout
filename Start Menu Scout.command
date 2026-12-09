#!/bin/bash
# Double-click to start Menu Scout (macOS). The first run sets things up (a few minutes); later runs start in seconds.
cd "$(dirname "$0")"
if ! command -v python3 >/dev/null; then
  echo "Python 3 is needed. Install it from https://www.python.org/downloads/ and double-click this file again."; read -n 1; exit 1
fi
if [ ! -d .venv ]; then
  echo "First run: setting up (this takes a few minutes)…"
  python3 -m venv .venv && .venv/bin/pip install -q --upgrade pip && .venv/bin/pip install -q -r requirements.txt playwright \
    && .venv/bin/python -m playwright install chromium || { echo "Setup failed. See the message above."; read -n 1; exit 1; }
fi
.venv/bin/python menu_scout.py
