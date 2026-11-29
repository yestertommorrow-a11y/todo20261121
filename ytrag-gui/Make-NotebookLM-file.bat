@echo off
rem Combine a ytrag output folder into one file for NotebookLM.
rem Drag a ytrag-<Channel> folder onto this file, or double-click it and choose the folder.
title Make NotebookLM file
cd /d "%~dp0"
rem Find Python: the "py" launcher first, then python on PATH.
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY goto :nopython

%PY% "%~dp0make_notebooklm.py" %*
echo.
if not defined YTRAG_NO_PAUSE pause
exit /b 0

:nopython
echo.
echo Python was not found on this computer.
echo Install it from https://www.python.org/downloads/ and tick
echo "Add python.exe to PATH" during setup, then try again.
echo.
if not defined YTRAG_NO_PAUSE pause
exit /b 1
