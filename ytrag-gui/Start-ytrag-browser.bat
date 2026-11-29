@echo off
rem Double-click to open the ytrag browser app. Keep this window open while you
rem use the page: it is the helper that runs ytrag. Close it to stop.
title ytrag browser app - keep this window open
cd /d "%~dp0"
rem Find Python: the "py" launcher first, then python on PATH.
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY goto :nopython

%PY% "%~dp0ytrag_web.py" %*
if errorlevel 1 if not defined YTRAG_NO_PAUSE pause
exit /b 0

:nopython
echo.
echo Python was not found on this computer.
echo Install it from https://www.python.org/downloads/ and tick
echo "Add python.exe to PATH" during setup, then double-click this file again.
echo.
if not defined YTRAG_NO_PAUSE pause
exit /b 1
