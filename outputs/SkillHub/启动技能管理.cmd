@echo off
setlocal
if /i "%~1"=="--check" (
  python.exe -B -X utf8 "%~dp0server.py" --check
  exit /b
)
rem Prefer a pythonw.exe that ships Tcl/Tk; fall back to the first pythonw.exe found.
set "PYW="
set "FIRST="
for /f "delims=" %%P in ('where.exe pythonw.exe 2^>nul') do (
  if not defined FIRST set "FIRST=%%P"
  if not defined PYW (
    if exist "%%~dpPpython.exe" (
      "%%~dpPpython.exe" -c "import tkinter" >nul 2>&1 && set "PYW=%%P"
    ) else (
      set "PYW=%%P"
    )
  )
)
if not defined PYW set "PYW=%FIRST%"
if defined PYW (
  start "" "%PYW%" -B -X utf8 "%~dp0Skill Hub.pyw"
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
