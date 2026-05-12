@echo off
setlocal EnableExtensions EnableDelayedExpansion

title AI_LAB Laboratory Stack Controller

REM ==========================================
REM 1. Path setup
REM ==========================================
set "ROOT_DIR=%~dp0"
if "%ROOT_DIR:~-1%"=="\" set "ROOT_DIR=%ROOT_DIR:~0,-1%"
set "NGINX_DIR=%ROOT_DIR%\nginx"
set "BACKEND_DIR=%ROOT_DIR%\backend"
set "FRONTEND_DIR=%ROOT_DIR%\frontend"
set "LOG_DIR=%ROOT_DIR%\logs"
set "DEPLOY_DIR=%NGINX_DIR%\html\ai"

if not exist "%LOG_DIR%" mkdir "%LOG_DIR%" >nul 2>&1
if not exist "%DEPLOY_DIR%" mkdir "%DEPLOY_DIR%" >nul 2>&1

REM Create timestamp
for /f %%I in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd_HHmmss"') do set "TS=%%I"
set "BE_LOG=%LOG_DIR%\backend_%TS%.log"
set "BE_ERR=%LOG_DIR%\error.log"

echo ==========================================
echo   AI_LAB Laboratory Module
echo ==========================================
echo [INFO] Root path: %ROOT_DIR%
echo [INFO] This startup.bat only runs AI_LAB.
echo [INFO] Run as Administrator if SQL access fails.
echo.

REM ==========================================
REM 2. Cleanup existing services
REM ==========================================
echo [STEP 1] Cleaning existing services...

REM Stop nginx
taskkill /f /im nginx.exe /t >nul 2>&1

REM Free occupied ports
call :FORCE_KILL_PORT 8080
call :FORCE_KILL_PORT 81

echo [OK] Cleanup finished.
echo.

REM ==========================================
REM 3. Frontend build and deploy
REM ==========================================
echo [STEP 2] Building frontend (npm run build)...
cd /d "%FRONTEND_DIR%"

REM Remove old dist folder first
if exist "dist" rd /s /q "dist"

REM Run frontend build
call npm run build

REM Check whether dist was generated
if not exist "dist\index.html" (
    echo [WARN] Frontend build did not produce dist\index.html.
    if not exist "%DEPLOY_DIR%\index.html" (
        echo [ERROR] No build output and no deployed static files found.
        echo [ERROR] Please run npm run build manually and inspect the error.
        pause
        exit /b 1
    )
    echo [WARN] Using existing deployed static files: %DEPLOY_DIR%
) else (
    echo [OK] Frontend build finished. Deploying to nginx html folder...
    robocopy "dist" "%DEPLOY_DIR%" /E /MIR /R:0 /W:0 >nul
)
echo.

REM ==========================================
REM 4. Start services (nginx and backend)
REM ==========================================

echo [STEP 3] Starting nginx...
if exist "%NGINX_DIR%\nginx.exe" (
    cd /d "%NGINX_DIR%"
    start "" "%NGINX_DIR%\nginx.exe" -c "%NGINX_DIR%\conf\nginx.conf"
)
if not exist "%NGINX_DIR%\nginx.exe" (
    echo [ERROR] nginx.exe not found: %NGINX_DIR%\nginx.exe
    pause
    exit /b 1
)

REM Start Python backend
echo [STEP 4] Starting Python backend (Port 8080)...
set "PY_EXE="
call :PICK_PYTHON "%BACKEND_DIR%\venv\Scripts\python.exe"
call :PICK_PYTHON "%ROOT_DIR%\.venv_local\Scripts\python.exe"
call :PICK_PYTHON "%ROOT_DIR%\.venv\Scripts\python.exe"
call :PICK_PYTHON "%ROOT_DIR%\venv\Scripts\python.exe"

if not defined PY_EXE (
    echo [ERROR] Python virtual environment not found.
    echo Checked:
    echo   %BACKEND_DIR%\venv\Scripts\python.exe
    echo   %ROOT_DIR%\.venv_local\Scripts\python.exe
    echo   %ROOT_DIR%\.venv\Scripts\python.exe
    echo   %ROOT_DIR%\venv\Scripts\python.exe
    pause
    exit /b 1
)

echo [OK] Using Python: %PY_EXE%
cd /d "%BACKEND_DIR%"
start "Backend" cmd /c "set PYTHONPATH=%ROOT_DIR%\backend&& set USE_SOCKETIO=0&& cd /d %BACKEND_DIR%&& \"%PY_EXE%\" -m waitress --host=127.0.0.1 --port=8080 server:app 1>>\"%BE_LOG%\" 2>>\"%BE_ERR%\""

REM ==========================================
REM 5. Status check
REM ==========================================
echo [WAIT] Waiting 3 seconds for backend startup...
timeout /t 3 >nul

echo.
echo ==========================================
echo            Current Status
echo ==========================================
tasklist /fi "imagename eq nginx.exe" | findstr /i "nginx.exe" >nul
if %errorlevel% equ 0 (echo  Nginx   : RUNNING) else (echo  Nginx   : FAILED)

tasklist /fi "imagename eq python.exe" | findstr /i "python.exe" >nul
if %errorlevel% equ 0 (echo  Backend : RUNNING) else (echo  Backend : FAILED)

netstat -ano | findstr ":81" | findstr "LISTENING" >nul
if %errorlevel% equ 0 (echo  Local UI: READY   http://127.0.0.1:81/ai/) else (echo  Local UI: FAILED)

echo  Static  : %DEPLOY_DIR%
echo ==========================================

cmd /k

REM ==========================================
REM Functions
REM ==========================================
:FORCE_KILL_PORT
for /f "tokens=5" %%a in ('netstat -aon ^| findstr ":%~1" ^| findstr "LISTENING"') do (
    taskkill /f /pid %%a >nul 2>&1
)
goto :eof

:PICK_PYTHON
if defined PY_EXE goto :eof
if not exist "%~1" goto :eof
"%~1" -V >nul 2>&1
if errorlevel 1 goto :eof
set "PY_EXE=%~1"
goto :eof
