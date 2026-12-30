@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  where py >nul 2>&1
  if errorlevel 1 (
    python -m venv .venv
  ) else (
    py -3.12 -m venv .venv
  )
  if errorlevel 1 goto :error
)
if not exist ".venv\storelens_ready.flag" (
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt -c constraints-tested.txt
  if errorlevel 1 goto :error
  echo ready>".venv\storelens_ready.flag"
)
echo StoreLens local app: http://127.0.0.1:8788
echo Open that URL in your browser when the server says Application startup complete.
".venv\Scripts\python.exe" run.py
pause
exit /b
:error
echo Installation failed. Install Python 3.12 and check package-network access.
pause
exit /b 1
