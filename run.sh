#!/usr/bin/env bash
# Start Job Hunt Copilot (macOS / Linux). First run installs what it needs.
cd "$(dirname "$0")"
if [ ! -d .venv ]; then
  echo "Setting up, this takes a minute the first time..."
  python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt
fi
.venv/bin/python -m streamlit run app.py
