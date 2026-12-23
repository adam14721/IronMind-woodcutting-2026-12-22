@echo off
rem Starts RSProx so the RuneLite it launches has the IronMind Live version of the Skill Recorder.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0recorder\start-rsprox.ps1"
pause
