@echo off
REM ---------------------------------------------------------------
REM  Sri Annapoorani Veg Delight - local preview
REM  Double-click this file (or run it from a terminal) to start the
REM  website on http://localhost:8000 using a private local database.
REM  It never touches your Neon / production database.
REM  Admin login for this preview:  admin / admin123
REM  Press Ctrl+C in this window to stop the site.
REM ---------------------------------------------------------------
setlocal
cd /d "%~dp0"

set APP_ENV=development
set DEPLOYMENT_ENV=development
set DATABASE_URL=sqlite:///./local_preview.db
set SMS_PROVIDER=mock
set PUBLIC_APP_URL=http://localhost:8000

if not exist ".venv\Scripts\python.exe" (
  echo Creating Python environment...
  py -3.11 -m venv .venv 2>nul || python -m venv .venv
)

echo Checking packages...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r backend\requirements.txt
if errorlevel 1 (
  echo Package install failed. Check your internet connection and try again.
  pause
  exit /b 1
)

".venv\Scripts\python.exe" scripts\seed_demo.py

echo.
echo  Website:  http://localhost:8000
echo  Kitchen:  http://localhost:8000/pages/login.html   (admin / admin123)
echo.
start "" /min cmd /c "timeout /t 5 /nobreak >nul & start http://localhost:8000/"
".venv\Scripts\python.exe" -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload --reload-dir backend
pause
