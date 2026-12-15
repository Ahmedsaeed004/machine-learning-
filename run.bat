@echo off
setlocal
cd /d "%~dp0"
title Course Assistant - RAG
echo ================================================
echo   Course Assistant (RAG) - starting up
echo ================================================
echo.

where python >nul 2>nul
if errorlevel 1 (
  echo Python is not on PATH. Install Python 3.10+ from python.org and tick
  echo "Add python.exe to PATH" during setup, then run this file again.
  pause
  exit /b 1
)

if not exist ".venv" (
  echo [1/3] Creating virtual environment .venv ...
  python -m venv .venv
  if errorlevel 1 goto :err
)

call ".venv\Scripts\activate.bat"

if not exist ".venv\.deps_installed" (
  echo [2/3] Installing requirements ^(first run only, 1-3 minutes^) ...
  python -m pip install --upgrade pip
  python -m pip install -r requirements.txt
  if errorlevel 1 goto :err
  echo done> ".venv\.deps_installed"
) else (
  echo [2/3] Requirements already installed.
)

echo [3/3] Opening the app in your browser ...
echo      (leave this window open; press Ctrl+C here to stop)
python -m streamlit run app.py
goto :eof

:err
echo.
echo Something failed above. Copy the error message and fix it, then run run.bat again.
pause
exit /b 1
