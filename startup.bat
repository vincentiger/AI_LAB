@echo off
chcp 65001 >nul
setlocal EnableExtensions EnableDelayedExpansion

title AI ERP Local Stack Controller

REM ==========================================
REM 1. 基本路徑配置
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

:: 產生時間戳記
for /f %%I in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd_HHmmss"') do set "TS=%%I"
set "BE_LOG=%LOG_DIR%\backend_%TS%.log"
set "BE_ERR=%LOG_DIR%\error.log"

echo ==========================================
echo    AI ERP 系統管理員 (Localhost 模式)
echo ==========================================

REM ==========================================
REM 2. 清理既存服務
REM ==========================================
echo [STEP 1] 正在清理服務環境...

:: 清除 Nginx
taskkill /f /im nginx.exe /t >nul 2>&1

:: 清除 Port 佔用
call :FORCE_KILL_PORT 8080
call :FORCE_KILL_PORT 81

echo [OK] 環境清理完畢。
echo.

REM ==========================================
REM 3. 前端編譯與本機部署
REM ==========================================
echo [STEP 2] 執行前端編譯 (npm run build)...
cd /d "%FRONTEND_DIR%"

:: 強制刪除舊的 dist 確保乾淨
if exist "dist" rd /s /q "dist"

:: 執行編譯
call npm run build

:: 💡 檢查 dist 是否真的產生了
if not exist "dist\index.html" (
    echo [❌ ERROR] dist 資料夾或 index.html 未生成！編譯失敗。
    echo 請手動執行 npm run build 檢查錯誤訊息。
    pause
    exit /b
)

echo [✅ OK] 編譯成功，準備部署至 Nginx 靜態目錄...
robocopy "dist" "%DEPLOY_DIR%" /E /MIR /R:0 /W:0 >nul
echo.

REM ==========================================
REM 4. 啟動服務 (Nginx & Backend)
REM ==========================================

echo [STEP 3] 啟動 Nginx...
if exist "%NGINX_DIR%\nginx.exe" (
    cd /d "%NGINX_DIR%"
    start "" "%NGINX_DIR%\nginx.exe" -c "%NGINX_DIR%\conf\nginx.conf"
)
if not exist "%NGINX_DIR%\nginx.exe" (
    echo [❌ ERROR] 找不到 nginx.exe: %NGINX_DIR%\nginx.exe
    pause
    exit /b 1
)

:: 啟動 Python Backend
echo [STEP 4] 啟動 Python Backend (Port 8080)...
set "PY_EXE=%BACKEND_DIR%\venv\Scripts\python.exe"
if not exist "%PY_EXE%" set "PY_EXE=%ROOT_DIR%\.venv_local\Scripts\python.exe"
if not exist "%PY_EXE%" set "PY_EXE=%ROOT_DIR%\.venv\Scripts\python.exe"
if not exist "%PY_EXE%" set "PY_EXE=%ROOT_DIR%\venv\Scripts\python.exe"
if exist "%PY_EXE%" (
    "%PY_EXE%" -V >nul 2>&1
)
if exist "%PY_EXE%" if not errorlevel 1 (
    cd /d "%ROOT_DIR%"
    start "Backend" cmd /c "set PYTHONPATH=%ROOT_DIR%\backend&& set USE_SOCKETIO=0&& cd /d %ROOT_DIR%&& \"%PY_EXE%\" -m waitress --host=127.0.0.1 --port=8080 backend.server:app 1>>\"%BE_LOG%\" 2>>\"%BE_ERR%\""
)
if not exist "%PY_EXE%" (
    echo [❌ ERROR] 找不到 Python 虛擬環境。
    echo 已檢查：
    echo   %BACKEND_DIR%\venv\Scripts\python.exe
    echo   %ROOT_DIR%\.venv_local\Scripts\python.exe
    echo   %ROOT_DIR%\.venv\Scripts\python.exe
    echo   %ROOT_DIR%\venv\Scripts\python.exe
    pause
    exit /b 1
)
if exist "%PY_EXE%" if errorlevel 1 (
    echo [❌ ERROR] 找不到 Python 虛擬環境。
    echo 偵測到 Python 執行檔存在，但目前無法啟動。
    echo 這通常表示 venv 是從別台電腦搬過來的，需要在本機重新建立。
    echo 當前路徑：%PY_EXE%
    pause
    exit /b 1
)

REM ==========================================
REM 5. 狀態檢查
REM ==========================================
echo [WAIT] 等待後端初始化 (3s)...
timeout /t 3 >nul

echo.
echo ==========================================
echo            系統運行狀態
echo ==========================================
tasklist /fi "imagename eq nginx.exe" | findstr /i "nginx.exe" >nul
if %errorlevel% equ 0 (echo  Nginx   : [RUNNING]) else (echo  Nginx   : [FAILED])

tasklist /fi "imagename eq python.exe" | findstr /i "python.exe" >nul
if %errorlevel% equ 0 (echo  Backend : [RUNNING]) else (echo  Backend : [FAILED])

netstat -ano | findstr ":81" | findstr "LISTENING" >nul
if %errorlevel% equ 0 (echo  Local UI : [READY]   -> http://127.0.0.1:81/ai/) else (echo  Local UI : [FAILED])

echo  Static  : [DEPLOYED] -> %DEPLOY_DIR%
echo ==========================================

cmd /k

REM ==========================================
REM 函數
REM ==========================================
:FORCE_KILL_PORT
for /f "tokens=5" %%a in ('netstat -aon ^| findstr ":%~1" ^| findstr "LISTENING"') do (
    taskkill /f /pid %%a >nul 2>&1
)
goto :eof
