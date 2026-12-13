@echo off
cd /d "%~dp0"
set "PORT=8770"

if not exist "venv\Scripts\python.exe" (
  echo [1/2] First run: creating Python 3.12 virtual environment and installing packages...
  echo        This can take 10-25 minutes. GPU will be detected automatically.
  powershell -NoProfile -ExecutionPolicy Bypass -File "scripts\install.ps1"
  if errorlevel 1 (
    echo Installation failed. See the messages above.
    pause
    exit /b 1
  )
)

rem If the app is already running, open it in the browser instead of starting a duplicate.
powershell -NoProfile -Command "try { $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 'http://127.0.0.1:%PORT%/api/system'; if ($r.StatusCode -eq 200) { exit 0 } else { exit 1 } } catch { exit 1 }"
if not errorlevel 1 (
  echo KaraokeSplit is already running at http://127.0.0.1:%PORT%
  start "" "http://127.0.0.1:%PORT%"
  exit /b 0
)

echo [2/2] Starting KaraokeSplit on http://127.0.0.1:%PORT%
"venv\Scripts\python.exe" server.py --port %PORT% --host 127.0.0.1 --open
if errorlevel 1 (
  echo Server stopped or failed to start.
  pause
)
