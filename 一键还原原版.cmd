@echo off
setlocal
set "APP=%~dp0app_main.py"
where python.exe >nul 2>nul
if not errorlevel 1 (
    "python.exe" "%APP%" --restore --launch
    if errorlevel 1 pause
    exit /b 0
)
echo [ERROR] Python 3 was not found. Please install Python 3.10+ from https://www.python.org/downloads/
echo and enable "Add python.exe to PATH" during installation.
pause
exit /b 1

pause
