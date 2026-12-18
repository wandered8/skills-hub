@echo off
setlocal
if /i "%~1"=="--check" (
  python.exe -B -X utf8 "%~dp0server.py" --check
  exit /b
)
where.exe pythonw.exe >nul 2>&1
if not errorlevel 1 (
  start "" pythonw.exe -B -X utf8 "%~dp0Skill Hub.pyw"
  exit /b
)
where.exe pyw.exe >nul 2>&1
if not errorlevel 1 (
  start "" pyw.exe -3 -B -X utf8 "%~dp0Skill Hub.pyw"
  exit /b
)
echo Please install Python 3.14 with Tcl/Tk and add Python to PATH.
pause
exit /b 1

