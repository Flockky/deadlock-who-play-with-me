@echo off
setlocal
cd /d "%~dp0"

rem Deadlock Teammates: standalone window with familiar players of the current match.
rem Usage: run.bat [--demo] [--port 27341] [--https-port 27342] [--no-server]

set "PY="
py -3 --version >nul 2>nul
if not errorlevel 1 set "PY=py -3"
if not defined PY (
  python --version >nul 2>nul
  if not errorlevel 1 set "PY=python"
)
if not defined PY (
  echo Python 3.10+ was not found. Install it from https://www.python.org/downloads/ and run run.bat again.
  pause
  exit /b 1
)

%PY% -c "import PySide6, cryptography" >nul 2>nul
if errorlevel 1 (
  echo Dependencies are missing ^(PySide6, cryptography^). Installing from requirements.txt ...
  %PY% -m pip install -r requirements.txt
  if errorlevel 1 (
    echo Could not install dependencies. Run manually: %PY% -m pip install -r requirements.txt
    pause
    exit /b 1
  )
)

echo Starting Deadlock Teammates...
echo On the first run Windows may ask to trust the local bridge certificate - click Yes.
%PY% -m app %*
if errorlevel 1 pause
endlocal
