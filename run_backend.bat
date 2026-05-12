@echo off
setlocal

cd /d "%~dp0"
echo [INFO] Please run this batch file as Administrator if SQL connection fails.

set "PY_EXE="
call :PICK_PYTHON "%CD%\.venv_local\Scripts\python.exe"
call :PICK_PYTHON "%CD%\.venv\Scripts\python.exe"
call :PICK_PYTHON "%CD%\backend\venv\Scripts\python.exe"
call :PICK_PYTHON "%CD%\venv\Scripts\python.exe"

if not defined PY_EXE (
  echo [ERROR] Python virtual environment not found or unusable.
  echo Checked:
  echo   %CD%\.venv_local\Scripts\python.exe
  echo   %CD%\.venv\Scripts\python.exe
  echo   %CD%\backend\venv\Scripts\python.exe
  echo   %CD%\venv\Scripts\python.exe
  pause
  exit /b 1
)

echo [OK] Using Python: %PY_EXE%

set "PYTHONPATH=%CD%\backend"
set "USE_SOCKETIO=0"
cd /d "%CD%\backend"
"%PY_EXE%" -m waitress --host=127.0.0.1 --port=8080 server:app
pause
endlocal

:PICK_PYTHON
if defined PY_EXE goto :eof
if not exist "%~1" goto :eof
"%~1" -V >nul 2>&1
if errorlevel 1 goto :eof
set "PY_EXE=%~1"
goto :eof


