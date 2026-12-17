@echo off
rem Double-click to start Job Hunt Copilot (Windows). First run installs what it needs.
cd /d "%~dp0"
if not exist .venv (
    echo Setting up, this takes a minute the first time...
    python -m venv .venv
    .venv\Scripts\python -m pip install -q -r requirements.txt
)
rem open the browser once the app has had a few seconds to start
start "" cmd /c "timeout /t 5 /nobreak >nul & start http://localhost:8502"
.venv\Scripts\python -m streamlit run app.py
pause
