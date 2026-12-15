@echo off
rem Double-click this file to start the birth chart app.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo First run: setting things up, this takes a minute...
  python -m venv .venv || goto :error
  ".venv\Scripts\python.exe" -m pip install -q -r requirements.txt || goto :error
)
if not exist "data\places.sqlite" (
  echo Building the city database ^(one time, about a minute^)...
  ".venv\Scripts\python.exe" tools\build_places_db.py || goto :error
)
echo.
echo The app is starting at http://127.0.0.1:5000
echo Keep this window open while you use it. Close it to stop the app.
echo.
rem Open the browser a few seconds from now, once the server is listening.
start "" /b powershell -NoProfile -Command "Start-Sleep 4; Start-Process 'http://127.0.0.1:5000'"
".venv\Scripts\python.exe" app.py
goto :eof

:error
echo.
echo Something went wrong during setup. Is Python installed? (python.org)
pause
