@echo off
REM PaperScope one-time setup for Windows. Double-click to install everything.
REM Options: setup.bat -NoShortcut   or   setup.bat -Uninstall
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1" %*
if errorlevel 1 exit /b 1
