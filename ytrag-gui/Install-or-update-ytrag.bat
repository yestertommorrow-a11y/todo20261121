@echo off
rem Double-click to install ytrag, or update it to the newest version.
title Install or update ytrag
cd /d "%~dp0"
rem Find Python: the "py" launcher first, then python on PATH.
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY goto :nopython

echo Installing pipx (the tool that installs ytrag)...
%PY% -m pip install --user --upgrade --disable-pip-version-check pipx
if errorlevel 1 goto :failed
%PY% -m pipx ensurepath >nul
echo.
echo Installing the newest ytrag...
%PY% -m pipx install --force ytrag
if errorlevel 1 goto :failed
echo.
echo Done. Start the app by double-clicking Start-ytrag-desktop.bat
echo or Start-ytrag-browser.bat in this folder.
echo.
if not defined YTRAG_NO_PAUSE pause
exit /b 0

:failed
echo.
echo Something went wrong (see the messages above). Check your internet
echo connection and try again.
echo.
if not defined YTRAG_NO_PAUSE pause
exit /b 1

:nopython
echo.
echo Python was not found on this computer.
echo Install it from https://www.python.org/downloads/ and tick
echo "Add python.exe to PATH" during setup, then double-click this file again.
echo.
if not defined YTRAG_NO_PAUSE pause
exit /b 1
