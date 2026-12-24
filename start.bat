@echo off
chcp 65001 >nul
setlocal EnableExtensions
set "PYTHONUTF8=1"
cd /d "%~dp0"

rem 问枝 · Windows 启动脚本
rem 首次运行会创建 .venv 并安装 requests。也可以先设置 CHAT_TREE_PYTHON 指向 Python 3.10+。

if not exist "app.py" (
    echo 未找到 app.py。请先将仓库完整下载或克隆，再双击文件夹里的 start.bat。
    pause
    exit /b 1
)

set "PY_CMD="
set "PY_ARGS="

if defined CHAT_TREE_PYTHON (
    "%CHAT_TREE_PYTHON%" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
    if not errorlevel 1 set "PY_CMD=%CHAT_TREE_PYTHON%"
)

if not defined PY_CMD (
    py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
    if not errorlevel 1 (
        set "PY_CMD=py"
        set "PY_ARGS=-3"
    )
)

if not defined PY_CMD (
    python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
    if not errorlevel 1 set "PY_CMD=python"
)

if not defined PY_CMD (
    echo.
    echo 未找到 Python 3.10 或更新版本。
    echo 请先从 https://www.python.org/downloads/windows/ 安装，
    echo 安装时勾选 "Add python.exe to PATH"，完成后重新双击 start.bat。
    echo.
    pause
    exit /b 1
)

set "VENV_DIR=.venv"
set "VENV_PY=%VENV_DIR%\Scripts\python.exe"
if not exist "%VENV_PY%" (
    echo 首次运行：正在创建 Python 虚拟环境 .venv …
    "%PY_CMD%" %PY_ARGS% -m venv "%VENV_DIR%"
    if errorlevel 1 (
        echo.
        echo 创建虚拟环境失败。请确认 Python 安装包含 venv 与 pip，或重新安装 Python 3.10+。
        pause
        exit /b 1
    )
)

"%VENV_PY%" -c "import requests" >nul 2>nul
if errorlevel 1 (
    echo 首次运行：正在安装 requests（需要联网，通常几秒钟）…
    "%VENV_PY%" -m pip install --disable-pip-version-check -r requirements.txt
    if errorlevel 1 (
        echo.
        echo 依赖安装失败。请检查网络后重新双击 start.bat。
        pause
        exit /b 1
    )
)

echo 正在启动问枝…浏览器会自动打开；按 Ctrl+C 可停止。
"%VENV_PY%" app.py --open-browser %*
set "STATUS=%ERRORLEVEL%"
if not "%STATUS%"=="0" (
    echo.
    echo 问枝未能启动（退出码 %STATUS%）。
    pause
)
exit /b %STATUS%
