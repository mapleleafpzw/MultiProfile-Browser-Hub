@echo off
chcp 65001 >nul
title MultiProfile Browser Hub - Windows Setup
cd /d "%~dp0"

echo ========================================================
echo          MultiProfile Browser Hub (Windows)
echo ========================================================
echo.

set "PY_EXE="
set "PYW_EXE="
if exist "runtime\python.exe" set "PY_EXE=runtime\python.exe"
if exist "runtime\pythonw.exe" set "PYW_EXE=runtime\pythonw.exe"
if "%PY_EXE%"=="" (
    if exist ".venv\Scripts\python.exe" set "PY_EXE=.venv\Scripts\python.exe"
    if exist ".venv\Scripts\pythonw.exe" set "PYW_EXE=.venv\Scripts\pythonw.exe"
)
if "%PY_EXE%"=="" (
    where python >nul 2>&1 && set "PY_EXE=python"
    where pythonw >nul 2>&1 && set "PYW_EXE=pythonw"
)

if "%PY_EXE%"=="" (
    echo [Error] No bundled runtime or system Python 3 found!
    echo Please download the Windows-Portable release or install Python 3.10+.
    pause
    exit /b 1
)

echo [1/3] Python runtime: %PY_EXE%
if not exist "data\profiles" mkdir "data\profiles"
if not exist "data\logs" mkdir "data\logs"

echo [2/3] Checking dependencies...
"%PY_EXE%" -c "import fastapi, uvicorn, pydantic, pyotp" >nul 2>&1
if errorlevel 1 (
    echo [*] Installing Python dependencies...
    "%PY_EXE%" -m pip install -r requirements.txt || "%PY_EXE%" -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
)

echo [3/3] Creating Desktop shortcut...
cscript //nologo "%~dp0create_desktop_shortcut.vbs" >nul 2>&1
if errorlevel 1 (
    powershell -NoProfile -ExecutionPolicy Bypass -Command "$d=[Environment]::GetFolderPath('Desktop'); $ws=New-Object -ComObject WScript.Shell; $s=$ws.CreateShortcut((Join-Path $d 'MultiProfile Browser Hub.lnk')); $py=Join-Path '%~dp0' 'runtime\pythonw.exe'; if(!(Test-Path $py)){$py='%PY_EXE%'}; $s.TargetPath=$py; $s.Arguments='"'+ (Join-Path '%~dp0' 'app_runner.py') +'"'; $s.WorkingDirectory='%~dp0'; $ico=Join-Path '%~dp0' 'logo.ico'; if(Test-Path $ico){$s.IconLocation=$ico+',0'}; $s.Save()" >nul 2>&1
)

echo [OK] Setup complete! Launching workspace...
if exist "%~dp0start_silent.vbs" (
    wscript.exe //nologo "%~dp0start_silent.vbs" >nul 2>&1
    if not errorlevel 1 exit /b 0
)
if not "%PYW_EXE%"=="" (
    start "" "%PYW_EXE%" "%~dp0app_runner.py"
) else (
    start "" "%PY_EXE%" "%~dp0app_runner.py"
)
exit /b 0
