@echo off
setlocal EnableExtensions

title AI_LAB Python Environment Setup

set "ROOT_DIR=%~dp0"
if "%ROOT_DIR:~-1%"=="\" set "ROOT_DIR=%ROOT_DIR:~0,-1%"
set "VENV_DIR=%ROOT_DIR%\.venv_local"
set "PY_EXE=%VENV_DIR%\Scripts\python.exe"

echo ==========================================
echo   AI_LAB Python Environment Setup
echo ==========================================
echo [INFO] Root path: %ROOT_DIR%
echo.

where py >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python launcher "py" not found.
    echo [ERROR] Please install Python 3.10 first.
    pause
    exit /b 1
)

echo [STEP 1] Check Python 3.10...
py -3.10 -V
if errorlevel 1 (
    echo [ERROR] Python 3.10 not found.
    echo [ERROR] Please install Python 3.10 first.
    pause
    exit /b 1
)
echo.

if exist "%VENV_DIR%" (
    echo [STEP 2] Remove old .venv_local...
    rmdir /s /q "%VENV_DIR%"
    if exist "%VENV_DIR%" (
        echo [ERROR] Failed to remove old .venv_local.
        pause
        exit /b 1
    )
) else (
    echo [STEP 2] No old .venv_local found.
)
echo.

echo [STEP 3] Create new virtual environment...
py -3.10 -m venv "%VENV_DIR%"
if errorlevel 1 (
    echo [ERROR] Failed to create virtual environment.
    pause
    exit /b 1
)
echo [OK] Virtual environment created.
echo.

echo [STEP 4] Upgrade pip...
"%PY_EXE%" -m pip install --upgrade pip --trusted-host pypi.org --trusted-host files.pythonhosted.org --trusted-host pypi.python.org
if errorlevel 1 (
    echo [ERROR] Failed to upgrade pip.
    pause
    exit /b 1
)
echo.

echo [STEP 5] Install requirements...
"%PY_EXE%" -m pip install -r "%ROOT_DIR%\requirements.txt" --trusted-host pypi.org --trusted-host files.pythonhosted.org --trusted-host pypi.python.org
if errorlevel 1 (
    echo [ERROR] Failed to install requirements.
    pause
    exit /b 1
)
echo.

echo [STEP 6] Verify environment...
"%PY_EXE%" -V
"%PY_EXE%" -c "import flask, waitress, pyodbc; print('ok')"
if errorlevel 1 (
    echo [ERROR] Environment verification failed.
    pause
    exit /b 1
)
echo.

echo ==========================================
echo Done.
echo ==========================================
echo [NEXT] Run: C:\ai_erp_itac\startup.bat
pause
exit /b 0
