@echo off
setlocal

set "ROOT=%~dp0"
set "VENV=%ROOT%.venv"
set "PYTHON=%VENV%\Scripts\python.exe"
set "PIP=%VENV%\Scripts\pip.exe"

echo ============================================================
echo  Aether Tracker — Server Launch
echo ============================================================
echo.

:: 1. Ensure Python Virtual Environment exists
if not exist "%PYTHON%" (
    echo [*] Creating virtual environment...
    python -m venv "%VENV%"
    if errorlevel 1 (
        echo [ERROR] Failed to create venv. Is Python 3.11+ installed?
        pause
        exit /b 1
    )
)

:: 2. Install / sync dependencies (fast startup: checks sentinel flag)
if not exist "%VENV%\.installed" (
    echo [*] Installing dependencies from requirements.txt...
    "%PIP%" install -r "%ROOT%requirements.txt" --quiet --disable-pip-version-check
    if errorlevel 1 (
        echo [ERROR] Dependency installation failed.
        pause
        exit /b 1
    )
    echo 1 > "%VENV%\.installed"
) else if "%1"=="--update" (
    echo [*] Updating dependencies...
    "%PIP%" install -r "%ROOT%requirements.txt" --disable-pip-version-check
)

:: 3. Check domain mapping in Windows hosts file
findstr /i "aethertracker.com" "%SystemRoot%\System32\drivers\etc\hosts" >nul 2>&1
if errorlevel 1 (
    echo [TIP] To enable opening 'http://aethertracker.com' in your browser:
    echo       Run setup_domain.bat once as Administrator!
    echo.
)

:: 4. Run the dual-port server (Port 80 for web, Port 8000 for local dev)
cd /d "%ROOT%"
"%PYTHON%" -m backend.server

if errorlevel 1 (
    echo.
    echo [ERROR] Server exited with an error.
    pause
)
