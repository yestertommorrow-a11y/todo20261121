@echo off
rem Double-click to open the ytrag desktop app. No command window stays open.
cd /d "%~dp0"
where pyw >nul 2>nul && (start "" pyw -3 "%~dp0ytrag_gui_v3.py" %* & exit /b 0)
where pythonw >nul 2>nul && (start "" pythonw "%~dp0ytrag_gui_v3.py" %* & exit /b 0)
goto :nopython

:nopython
echo.
echo Python was not found on this computer.
echo Install it from https://www.python.org/downloads/ and tick
echo "Add python.exe to PATH" during setup, then double-click this file again.
echo.
if not defined YTRAG_NO_PAUSE pause
exit /b 1
