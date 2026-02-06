@echo off
setlocal
cd /d "%~dp0\.."

if not exist .venv (
  echo No existe .venv. Ejecuta scripts\setup_windows.bat primero.
  exit /b 1
)

call .venv\Scripts\activate
python app.py
endlocal
