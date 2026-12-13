@echo off
set "PORT=8770"
echo Stopping KaraokeSplit on port %PORT% ...
powershell -NoProfile -Command "$c = Get-NetTCPConnection -LocalPort %PORT% -State Listen -ErrorAction SilentlyContinue; if ($c) { $c | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue; Write-Host ('Stopped PID ' + $_.OwningProcess) } } else { Write-Host 'Not running.' }"
timeout /t 1 >nul
