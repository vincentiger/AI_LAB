@echo off
chcp 65001 >nul
setlocal EnableExtensions EnableDelayedExpansion

title AI ERP First-Time Setup

set "ROOT_DIR=%~dp0"
if "%ROOT_DIR:~-1%"=="\" set "ROOT_DIR=%ROOT_DIR:~0,-1%"
set "BACKEND_DIR=%ROOT_DIR%\backend"
set "FRONTEND_DIR=%ROOT_DIR%\frontend"
set "VENV_DIR=%ROOT_DIR%\.venv_local"
set "ENV_FILE=%ROOT_DIR%\.env"
set "ENV_EXAMPLE=%ROOT_DIR%\.env.example"

echo ==========================================
echo    AI ERP 新電腦第一次安裝
echo ==========================================
echo Root: %ROOT_DIR%
echo.

call :CHECK_COMMAND git "Git"
if errorlevel 1 goto :FAIL

call :CHECK_COMMAND npm "Node.js / npm"
if errorlevel 1 goto :FAIL

call :FIND_PYTHON
if errorlevel 1 goto :FAIL

echo [STEP 1] 準備本機設定檔...
if not exist "%ENV_FILE%" (
    if not exist "%ENV_EXAMPLE%" (
        echo [ERROR] 找不到 .env.example，無法建立 .env。
        goto :FAIL
    )
    copy /y "%ENV_EXAMPLE%" "%ENV_FILE%" >nul
    echo [OK] 已建立 .env
    echo [NOTICE] 請先編輯 .env，填入這台電腦自己的 SQL Server 設定。
) else (
    echo [OK] 已存在 .env，保留現有設定。
)
echo.

echo [STEP 2] 建立必要資料夾...
if not exist "%ROOT_DIR%\logs" mkdir "%ROOT_DIR%\logs" >nul 2>&1
if not exist "%ROOT_DIR%\uploads" mkdir "%ROOT_DIR%\uploads" >nul 2>&1
if not exist "%ROOT_DIR%\nginx\html\ai" mkdir "%ROOT_DIR%\nginx\html\ai" >nul 2>&1
echo [OK] 資料夾檢查完成。
echo.

echo [STEP 3] 建立或檢查 Python 虛擬環境...
if not exist "%VENV_DIR%\Scripts\python.exe" (
    echo [RUN] %PY_CMD% -m venv "%VENV_DIR%"
    call %PY_CMD% -m venv "%VENV_DIR%"
    if errorlevel 1 (
        echo [ERROR] 建立虛擬環境失敗。
        goto :FAIL
    )
) else (
    echo [OK] 已存在 .venv_local
)

"%VENV_DIR%\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 (
    echo [ERROR] pip 升級失敗。
    goto :FAIL
)

"%VENV_DIR%\Scripts\python.exe" -m pip install -r "%ROOT_DIR%\requirements.txt"
if errorlevel 1 (
    echo [ERROR] Python 套件安裝失敗。
    goto :FAIL
)
echo [OK] Python 環境完成。
echo.

echo [STEP 4] 安裝前端套件...
pushd "%FRONTEND_DIR%"
call npm install
if errorlevel 1 (
    popd
    echo [ERROR] 前端 npm install 失敗。
    goto :FAIL
)
popd
echo [OK] 前端套件完成。
echo.

echo [STEP 5] 環境提醒...
findstr /b /c:"DB_UID=your_sql_user" "%ENV_FILE%" >nul && echo [NOTICE] .env 仍是範例帳號，請先改成正式資料庫設定。
findstr /b /c:"DB_PWD=your_sql_password" "%ENV_FILE%" >nul && echo [NOTICE] .env 仍是範例密碼，請先改成正式資料庫設定。
findstr /b /c:"SOFFICE_PATH=C:\Program Files\LibreOffice\program\soffice.exe" "%ENV_FILE%" >nul && if not exist "C:\Program Files\LibreOffice\program\soffice.exe" echo [NOTICE] 尚未找到 LibreOffice，若會用到 DOCX/PDF 轉換，請安裝或更新 SOFFICE_PATH。
echo.

echo ==========================================
echo 安裝完成
echo ==========================================
echo 建議下一步：
echo 1. 編輯 %ENV_FILE%
echo 2. 先測後端：
echo    cd /d "%BACKEND_DIR%"
echo    set PYTHONPATH=%ROOT_DIR%\backend
echo    set USE_SOCKETIO=0
echo    "%VENV_DIR%\Scripts\python.exe" -m waitress --host=127.0.0.1 --port=8080 server:app
echo 3. 後端正常後，再執行 startup.bat
echo.
pause
exit /b 0

:CHECK_COMMAND
where %~1 >nul 2>&1
if errorlevel 1 (
    echo [ERROR] 找不到 %~2。請先安裝後再重新執行。
    exit /b 1
)
echo [OK] 已找到 %~2
exit /b 0

:FIND_PYTHON
where py >nul 2>&1
if not errorlevel 1 (
    set "PY_CMD=py -3"
    echo [OK] 已找到 Python Launcher
    exit /b 0
)

where python >nul 2>&1
if not errorlevel 1 (
    set "PY_CMD=python"
    echo [OK] 已找到 python
    exit /b 0
)

echo [ERROR] 找不到 Python。請先安裝 Python 3。
exit /b 1

:FAIL
echo.
echo 安裝未完成，請先修正上面的錯誤後再重試。
pause
exit /b 1
