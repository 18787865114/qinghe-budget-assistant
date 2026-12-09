@echo off
setlocal
cd /d "%~dp0"
echo Close the running demo server before resetting the synthetic data.
where py >nul 2>nul
if %errorlevel% equ 0 (
    py -3 server.py --reset --init-only
) else (
    python server.py --reset --init-only
)
if errorlevel 1 (
    echo Reset failed. Check Python and close the running server.
    pause
    exit /b 1
)
echo Synthetic demonstration data reset successfully.
