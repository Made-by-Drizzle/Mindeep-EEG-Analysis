@echo off
chcp 65001 >nul
cd /d "%~dp0"
setlocal

set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (
    where python >nul 2>nul && set "PY=python"
)
if not defined PY (
    echo Python 3.10+ was not found. Please install Python and retry.
    pause
    exit /b 1
)

%PY% -c "import numpy, scipy, pywt, PIL" >nul 2>nul
if errorlevel 1 %PY% -m pip install -r "%~dp0requirements.txt"

%PY% -B "代码\生成结果.py" %*
if errorlevel 1 pause
