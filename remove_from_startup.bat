@echo off
setlocal

echo ============================================================
echo  Aether Tracker — Remove from Windows Startup
echo ============================================================
echo.

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
    "$startup = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\Startup'; " ^
    "$lnk = Join-Path $startup 'Aether Tracker.lnk'; " ^
    "if (Test-Path $lnk) { Remove-Item $lnk -Force; Write-Host '[*] Startup shortcut removed successfully.' } else { Write-Host '[*] No Aether Tracker startup shortcut was found.' }"

echo.
pause
