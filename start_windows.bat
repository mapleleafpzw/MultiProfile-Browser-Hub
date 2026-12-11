@echo off
chcp 65001 >nul
title MultiProfile Browser Hub
cd /d "%~dp0"
if exist "runtime\pythonw.exe" (
    start "" "runtime\pythonw.exe" app_runner.py
    exit /b 0
)
if exist "runtime\python.exe" (
    start "" "runtime\python.exe" app_runner.py
    exit /b 0
)
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" app_runner.py
    exit /b 0
)
where pythonw >nul 2>&1
if not errorlevel 1 (
    start "" pythonw app_runner.py
    exit /b 0
)
where python >nul 2>&1
if not errorlevel 1 (
    start "" python app_runner.py
    exit /b 0
)
echo [Error] Python 3 not found. Please run install_windows.bat first.
pause
