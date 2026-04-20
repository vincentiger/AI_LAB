@echo off
chcp 65001 > nul
title AI ERP Backend - Start Server

set "ROOT=%~dp0.."
for %%I in ("%ROOT%") do set "ROOT=%%~fI"
set "BE=%ROOT%\backend"
set "VENV=%BE%\venv"
if not exist "%VENV%\Scripts\python.exe" set "VENV=%ROOT%\.venv_local"
if not exist "%VENV%\Scripts\python.exe" set "VENV=%ROOT%\.venv"
if not exist "%VENV%\Scripts\python.exe" set "VENV=%ROOT%\venv"

echo ==========================================
echo   AI ERP Backend - Start Server
echo ==========================================

if not exist "%VENV%\Scripts\python.exe" (
  echo [ERROR] Virtual environment not found.
  echo Checked:
  echo   %BE%\venv\Scripts\python.exe
  echo   %ROOT%\.venv_local\Scripts\python.exe
  echo   %ROOT%\.venv\Scripts\python.exe
  echo   %ROOT%\venv\Scripts\python.exe
  pause
  exit /b 1
)

"%VENV%\Scripts\python.exe" -V >nul 2>&1
if errorlevel 1 (
  echo [ERROR] Python executable exists but cannot start.
  echo This virtual environment was likely copied from another machine.
  echo Please recreate the venv on this computer.
  pause
  exit /b 1
)

cd /d "%ROOT%"

echo [1/2] Starting backend with waitress...
cmd /c "set PYTHONPATH=%ROOT%\backend&& set USE_SOCKETIO=0&& cd /d %ROOT%&& \"%VENV%\Scripts\python.exe\" -m waitress --host=127.0.0.1 --port=8080 backend.server:app"

pause
