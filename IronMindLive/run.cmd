@echo off
rem Makes the Python environment the first time, then runs the script it was given.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Setting up Python for IronMind Live. This happens once.
  py -3 -m venv .venv || python -m venv .venv || goto end
)
".venv\Scripts\python.exe" -c "import psutil" 2>nul || ".venv\Scripts\python.exe" -m pip install --quiet -r requirements.txt || goto end
".venv\Scripts\python.exe" -B %*
:end
pause
