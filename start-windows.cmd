@echo off
setlocal
where py >nul 2>nul
if %ERRORLEVEL% EQU 0 (
    py -3 "%~dp0claude_migrate.py" --ui %*
) else (
    python "%~dp0claude_migrate.py" --ui %*
)
if errorlevel 1 (
    echo.
    echo The picker could not start. Check the message above and ensure Python 3.10 or later is available.
    pause
    exit /b 1
)
