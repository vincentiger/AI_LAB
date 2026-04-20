@echo off
setlocal
cd /d "%~dp0"

set "VENV=%CD%\.venv_local"
if not exist "%VENV%\Scripts\python.exe" set "VENV=%CD%\.venv"
if not exist "%VENV%\Scripts\python.exe" set "VENV=%CD%\backend\venv"
if not exist "%VENV%\Scripts\python.exe" set "VENV=%CD%\venv"
if not exist "%VENV%\Scripts\python.exe" (
  echo [ERROR] .venv not found: %VENV%\Scripts\python.exe
  pause
  exit /b 1
)

"%VENV%\Scripts\python.exe" -V >nul 2>&1
if errorlevel 1 (
  echo [ERROR] Python executable exists but cannot start.
  echo This virtual environment was likely copied from another machine.
  echo Please recreate the venv locally first.
  pause
  exit /b 1
)

set "PYTHONPATH=%CD%\backend"
set "USE_SOCKETIO=0"
"%VENV%\Scripts\python.exe" -m waitress --host=127.0.0.1 --port=8080 backend.server:app
pause
endlocal


