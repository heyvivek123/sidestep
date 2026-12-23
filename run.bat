@echo off
rem Starts Sidestep on Windows. The first run installs what it needs into .venv-windows.
setlocal
cd /d "%~dp0"
set "ENV=%~dp0.venv-windows"
if exist "%ENV%\ready" if exist "%ENV%\Scripts\python.exe" goto start

set "CHECK=import sys; sys.exit(sys.version_info < (3, 11))"
set "PY=py -3"
%PY% -c "%CHECK%" >nul 2>nul
if not errorlevel 1 goto setup
set "PY=python"
%PY% -c "%CHECK%" >nul 2>nul
if not errorlevel 1 goto setup
goto nopython

:setup
echo Setting up Sidestep. This happens only once and can take a minute.
%PY% -m venv --clear "%ENV%"
if errorlevel 1 goto failed
"%ENV%\Scripts\python.exe" -m pip install --quiet --disable-pip-version-check -e .
if errorlevel 1 goto failed
echo ok> "%ENV%\ready"

:start
set "RUN=%ENV%\Scripts\pythonw.exe"
if not exist "%RUN%" set "RUN=%ENV%\Scripts\python.exe"
start "" "%RUN%" -m sidestep %*
exit /b 0

:nopython
echo Sidestep needs Python 3.11 or newer. Get it from https://www.python.org/downloads/ and run this again.
pause
exit /b 1

:failed
echo Setup did not finish. The message above says why.
pause
exit /b 1
