@echo off
chcp 65001 >nul
cd /d "%~dp0"
if exist .venv\Scripts\python.exe goto run

echo Первый запуск: создаю окружение и ставлю библиотеки. Это займёт пару минут...
py -3 -m venv .venv 2>nul
if not exist .venv\Scripts\python.exe python -m venv .venv
if not exist .venv\Scripts\python.exe (
    echo.
    echo Не найден Python. Установи Python 3.12 с https://www.python.org/downloads/
    echo и при установке поставь галочку "Add python.exe to PATH".
    pause
    exit /b 1
)
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -r requirements.txt
if errorlevel 1 (
    echo.
    echo Не удалось установить библиотеки. Проверь интернет и запусти run.bat ещё раз.
    rmdir /s /q .venv
    pause
    exit /b 1
)

:run
.venv\Scripts\python -m jarvis
if errorlevel 1 pause
