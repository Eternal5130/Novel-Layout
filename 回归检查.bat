@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

set "PYTHONUTF8=1"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" "scripts\run_sample_regression.py" %*
) else (
    python "scripts\run_sample_regression.py" %*
)

echo.
if errorlevel 1 (
    echo 回归检查未通过。
) else (
    echo 回归检查通过。
)
pause