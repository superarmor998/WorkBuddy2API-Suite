@echo off
rem WorkBuddy2API-Suite 本地直跑（无需 Docker）
rem 用法：双击或在命令行运行 start-suite.bat
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Python 3.9+ not found in PATH
  pause
  exit /b 1
)
python -X utf8 -m suite.entrypoint %*