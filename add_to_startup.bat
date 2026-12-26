@echo off
setlocal

set "ROOT=%~dp0"
:: Strip trailing backslash
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"

echo ============================================================
echo  Aether Tracker — Add to Windows Startup
echo ============================================================
echo.
echo Choose how you want Aether Tracker to launch when Windows starts:
echo.
echo  [1] Background Silent (Recommended)
echo      - Server runs invisibly in the background.
echo      - No command prompt window pops up on startup.
echo.
echo  [2] Visible Window
echo      - Standard Command Prompt window appears on startup.
echo.
echo  [3] Cancel
echo.
set /p choice="Enter choice (1, 2, or 3) [Default: 1]: "

if "%choice%"=="" set choice=1
if "%choice%"=="3" (
    echo [*] Operation cancelled.
    pause
    exit /b
)

if "%choice%"=="2" (
    set "TARGET=%ROOT%\start.bat"
    set "DESC=Aether Tracker Server (Visible)"
) else (
    set "TARGET=%ROOT%\start_background.vbs"
    set "DESC=Aether Tracker Server (Background Silent)"
)

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
    "$ws = New-Object -ComObject WScript.Shell; " ^
    "$startup = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\Startup'; " ^
    "$sc = $ws.CreateShortcut((Join-Path $startup 'Aether Tracker.lnk')); " ^
    "$sc.TargetPath = '%TARGET%'; " ^
    "$sc.WorkingDirectory = '%ROOT%'; " ^
    "$sc.Description = '%DESC%'; " ^
    "$sc.Save(); "

if errorlevel 1 (
    echo.
    echo [ERROR] Failed to create startup shortcut.
    pause
    exit /b 1
)

echo.
echo ============================================================
echo  [SUCCESS] Aether Tracker will now auto-launch on Windows startup!
echo  Shortcut created in your Windows Startup folder.
echo  Target: %TARGET%
echo ============================================================
echo.
set /p startnow="Do you want to start the server right now? (Y/N) [Default: Y]: "
if "%startnow%"=="" set startnow=Y
if /i "%startnow%"=="Y" (
    echo [*] Starting server...
    if "%choice%"=="2" (
        start "" "%ROOT%\start.bat"
    ) else (
        wscript "%ROOT%\start_background.vbs"
    )
    echo [*] Server is now running!
)
echo.
pause
