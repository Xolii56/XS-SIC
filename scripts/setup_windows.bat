@echo off
setlocal

echo == XS-SIC / Voice Control setup (Windows) ==

where python >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Python no esta en PATH.
  echo Instala Python 3.11+ desde:
  echo https://www.python.org/downloads/windows/
  exit /b 1
)

if not exist .venv (
  echo Creando entorno virtual .venv...
  python -m venv .venv
)

call .venv\Scripts\activate

python -m pip install --upgrade pip

if exist requirements.txt (
  echo Instalando dependencias...
  pip install -r requirements.txt
) else (
  echo [ERROR] No existe requirements.txt
  echo Crea uno con: pip freeze ^> requirements.txt
  exit /b 1
)

if not exist models mkdir models

echo.
echo == Siguientes pasos ==
echo 1) Descarga un modelo Vosk (ES) y descomprime dentro de .\models\
echo    https://alphacephei.com/vosk/models
echo.
echo 2) Instala vJoy (driver) si vas a usar salida vJoy:
echo    https://sourceforge.net/projects/vjoystick/
echo.
echo 3) Ejecuta la app:
echo    python app.py
echo.
echo Setup completado.
endlocal
