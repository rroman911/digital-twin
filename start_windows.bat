@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  py -3.12 -m venv .venv
  if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" -c "import django; assert django.get_version() == '5.2.20'" 2>nul
if errorlevel 1 (
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" manage.py migrate --noinput
if errorlevel 1 goto failed
echo Open http://127.0.0.1:8000 in your browser.
".venv\Scripts\python.exe" manage.py runserver 127.0.0.1:8000
if errorlevel 1 goto failed
exit /b 0
:failed
echo Setup failed. Verify Python 3.12, internet access and port 8000.
pause
exit /b 1
