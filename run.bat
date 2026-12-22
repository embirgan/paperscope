@echo off
REM PaperScope launcher for Windows. Double-click to run.
REM First run creates a private virtual environment in .venv and installs dependencies.
setlocal
cd /d "%~dp0"
if "%PAPERSCOPE_PORT%"=="" set PAPERSCOPE_PORT=8501

if exist ".venv\Scripts\python.exe" goto deps
echo First run: creating virtual environment...
py -3 -m venv .venv >nul 2>nul
if not exist ".venv\Scripts\python.exe" python -m venv .venv
if not exist ".venv\Scripts\python.exe" (
  echo PaperScope needs Python 3.9 or newer: https://www.python.org/downloads/
  pause
  exit /b 1
)

:deps
echo Checking dependencies...
".venv\Scripts\python.exe" -m pip install -q --disable-pip-version-check -r requirements.txt
if errorlevel 1 (
  echo Dependency install failed - are you online?
  pause
  exit /b 1
)

start "" cmd /c "timeout /t 4 >nul & start http://localhost:%PAPERSCOPE_PORT%"
echo PaperScope is running at http://localhost:%PAPERSCOPE_PORT%  (close this window to stop)
".venv\Scripts\python.exe" -m streamlit run app.py --server.port %PAPERSCOPE_PORT%
pause
