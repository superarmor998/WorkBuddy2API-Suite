@echo off
rem WorkBuddy2API-Suite ?????????? Docker?
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Python 3.9+ not found in PATH
  pause
  exit /b 1
)
python -X utf8 run.py %*
