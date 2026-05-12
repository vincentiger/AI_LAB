@echo off
title AI ERP Backend - Start Server

set "ROOT=%~dp0.."
for %%I in ("%ROOT%") do set "ROOT=%%~fI"
set "BE=%ROOT%\backend"
set "PY_EXE="
call :PICK_PYTHON "%BE%\venv\Scripts\python.exe"
call :PICK_PYTHON "%ROOT%\.venv_local\Scripts\python.exe"
call :PICK_PYTHON "%ROOT%\.venv\Scripts\python.exe"
call :PICK_PYTHON "%ROOT%\venv\Scripts\python.exe"

echo ==========================================
echo   AI ERP Backend - Start Server
echo ==========================================
echo [INFO] Please run this batch file as Administrator if SQL connection fails.

if not defined PY_EXE (
  echo [ERROR] Virtual environment not found.
  echo Checked:
  echo   %BE%\venv\Scripts\python.exe
  echo   %ROOT%\.venv_local\Scripts\python.exe
  echo   %ROOT%\.venv\Scripts\python.exe
  echo   %ROOT%\venv\Scripts\python.exe
  pause
  exit /b 1
)

echo [OK] Using Python: %PY_EXE%

cd /d "%BE%"

echo [1/2] Starting backend with waitress...
cmd /c "set PYTHONPATH=%ROOT%\backend&& set USE_SOCKETIO=0&& cd /d %BE%&& \"%PY_EXE%\" -m waitress --host=127.0.0.1 --port=8080 server:app"

pause

:PICK_PYTHON
if defined PY_EXE goto :eof
if not exist "%~1" goto :eof
"%~1" -V >nul 2>&1
if errorlevel 1 goto :eof
set "PY_EXE=%~1"
goto :eof
