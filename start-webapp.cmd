@echo off
cd /d "%~dp0"
python backend\web_build.py
if errorlevel 1 (
  pause
  exit /b 1
)
python backend\gleisplan.py %*
if errorlevel 1 pause
