@echo off
echo This is the OLD nearest-tree script. It is not the learning AI.
choice /c AN /n /m "Press A to run the AI instead, or N to run the nearest-tree script: "
if errorlevel 2 goto nearest
call "%~dp0run.cmd" play.py play --policy ai --minutes 10
exit /b
:nearest
call "%~dp0run.cmd" play.py play --policy nearest --minutes 10
