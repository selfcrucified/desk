@echo off
setlocal
cd /d "%~dp0"
if exist "%~dp0python-path.txt" (
  set /p DESK_PY=<"%~dp0python-path.txt"
  goto configured
)
where py >nul 2>nul
if not errorlevel 1 (
  py -3 -c "import tkinter" >nul 2>nul
  if not errorlevel 1 (
    start "" pyw -3 "%~dp0main.py"
    exit /b
  )
)
where python >nul 2>nul
if not errorlevel 1 (
  python -c "import tkinter" >nul 2>nul
  if not errorlevel 1 (
    start "" pythonw "%~dp0main.py"
    exit /b
  )
)
echo Cannot find Python with Tkinter. Specify the full path to pythonw.exe in python-path.txt.
pause
exit /b 1
:configured
if exist "%DESK_PY%" (
  start "" "%DESK_PY%" "%~dp0main.py"
  exit /b
)
echo Configured Python is missing. Update python-path.txt.
pause
exit /b 1
