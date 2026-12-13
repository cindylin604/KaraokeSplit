@echo off
cd /d "%~dp0"
set "PORT=8770"

if not exist "venv\Scripts\python.exe" (
  echo [1/3] Creating Python 3.12 virtual environment...
  py -3.12 -m venv venv
  if errorlevel 1 (
    echo Python 3.12 not found. Install via: winget install Python.Python.3.12
    pause
    exit /b 1
  )
  echo [2/3] Installing packages...
  "venv\Scripts\python.exe" -m pip install --upgrade pip
  "venv\Scripts\python.exe" -m pip install --retries 20 --timeout 120 -r requirements.txt
  if errorlevel 1 (
    echo Package installation failed.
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

echo [3/3] Starting KaraokeSplit on http://127.0.0.1:%PORT%
"venv\Scripts\python.exe" server.py --port %PORT% --host 127.0.0.1 --open
if errorlevel 1 (
  echo Server stopped or failed to start.
  pause
)
