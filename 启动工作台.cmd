@echo off
cd /d "%~dp0"
if not exist "%~dp0.venv\Scripts\pythonw.exe" (
  powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_env.ps1"
  if errorlevel 1 exit /b 1
)
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0main.py"
