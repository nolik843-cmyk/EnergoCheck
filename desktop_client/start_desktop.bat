@echo off
cd /d "%~dp0"
python energocheck_desktop.py
if errorlevel 1 (
    echo.
    echo Не удалось запустить desktop-клиент.
    echo Проверьте, что Python установлен и доступен командой python.
    pause
)
