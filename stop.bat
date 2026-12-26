@echo off
setlocal

echo ============================================================
echo  Aether Tracker — Stop Server
echo ============================================================
echo.

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
    "$stopped = $false; " ^
    "$procs = Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*Aether Tracker*.venv*' -or $_.CommandLine -like '*backend.server*' -or $_.CommandLine -like '*uvicorn*backend.main:app*' }; " ^
    "foreach ($p in $procs) { " ^
    "    if ($p.ProcessId -ne $PID) { " ^
    "        Write-Host ('[*] Stopping process ' + $p.ProcessId + ' (' + $p.Name + ')...'); " ^
    "        Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue; " ^
    "        $stopped = $true; " ^
    "    } " ^
    "}; " ^
    "if (-not $stopped) { " ^
    "    Write-Host '[*] No running Aether Tracker server process found.'; " ^
    "} else { " ^
    "    Write-Host '[*] Server stopped successfully.'; " ^
    "}"

echo.
pause
