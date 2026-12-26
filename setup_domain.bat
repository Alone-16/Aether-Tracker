@echo off
setlocal EnableDelayedExpansion

:: Check for administrative privileges
net session >nul 2>&1
if %errorLevel% neq 0 (
    echo [*] Requesting Administrator privileges to update hosts file...
    powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process cmd -ArgumentList '/c \"\"%~f0\" elevated\"' -Verb RunAs"
    exit /b
)

set "HOSTS_FILE=%SystemRoot%\System32\drivers\etc\hosts"

echo ============================================================
echo  Aether Tracker — Local Domain Setup
echo ============================================================
echo.

findstr /i "aethertracker.com" "%HOSTS_FILE%" >nul 2>&1
if %errorLevel% equ 0 (
    echo [*] 'aethertracker.com' is already configured in:
    echo     %HOSTS_FILE%
) else (
    echo [*] Adding aethertracker.com to %HOSTS_FILE%...
    echo. >> "%HOSTS_FILE%"
    echo # Aether Tracker local domain mapping >> "%HOSTS_FILE%"
    echo 127.0.0.1 aethertracker.com >> "%HOSTS_FILE%"
    echo 127.0.0.1 www.aethertracker.com >> "%HOSTS_FILE%"
    echo [*] Successfully added domain mapping.
)

echo [*] Flushing Windows DNS resolver cache...
ipconfig /flushdns >nul

echo.
echo ============================================================
echo  [SUCCESS] Domain configured!
echo  You can now type:
echo    http://aethertracker.com
echo  in Chrome, Edge, Firefox, or any browser.
echo ============================================================
echo.

if "%1"=="elevated" (
    echo Press any key to close this window...
    pause >nul
)
