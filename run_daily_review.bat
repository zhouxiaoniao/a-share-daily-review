@echo off
chcp 65001 >nul
cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" (
    .venv\Scripts\python.exe scripts\main.py %*
) else (
    python scripts\main.py %*
)

if %errorlevel% neq 0 (
    echo.
    echo [错误] 运行失败，请检查日志或先运行 setup_windows.bat。
    exit /b %errorlevel%
)
