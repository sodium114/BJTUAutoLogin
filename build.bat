@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "BJTU_PYTHON=python"
if exist ".venv\Scripts\python.exe" set "BJTU_PYTHON=.venv\Scripts\python.exe"

echo [1/3] 检查 Python 环境...
"%BJTU_PYTHON%" --version
if errorlevel 1 goto :failed

echo [2/3] 安装运行和打包依赖...
"%BJTU_PYTHON%" -m pip install -r requirements.txt
if errorlevel 1 goto :failed
"%BJTU_PYTHON%" -m pip install pyinstaller
if errorlevel 1 goto :failed

echo [3/3] 构建桌面程序...
"%BJTU_PYTHON%" -m PyInstaller --onefile --windowed --clean --noconfirm --icon=resources/icon.ico --add-data "src/web;web" --add-data "resources/icon.ico;resources" --hidden-import=webview.platforms.winforms --hidden-import=clr --collect-all webview --name BJTUAutoLogin src/main.py
if errorlevel 1 goto :failed

echo.
echo 构建完成：dist\BJTUAutoLogin.exe
pause
exit /b 0

:failed
echo.
echo 操作失败，请检查上方错误信息。需要 Python 3.10 或更新版本。
pause
exit /b 1
