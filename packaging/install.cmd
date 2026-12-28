@echo off
setlocal
"%~dp0bin\windows-x64\runtime\python.exe" -I -B -X utf8 "%~dp0scripts\install.py"
if errorlevel 1 (
  echo Installation failed.
  pause
  exit /b 1
)
pause
