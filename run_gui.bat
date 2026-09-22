@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "BJTU_PYTHON=python"
if exist ".venv\Scripts\python.exe" set "BJTU_PYTHON=.venv\Scripts\python.exe"
"%BJTU_PYTHON%" src\main.py
if errorlevel 1 (
    echo 程序启动失败，请安装 Python 3.10+ 并运行 python -m pip install -r requirements.txt
    pause
)
