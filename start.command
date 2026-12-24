#!/bin/sh
# 问枝 · macOS 启动脚本
# Finder 里双击即可。首次运行会在当前文件夹创建 .venv 并安装 requests。
set -u

cd "$(dirname "$0")" || exit 1

pause() {
    printf '\n按回车键关闭窗口…'
    if [ -t 0 ]; then
        read -r _dummy
    fi
}

fail() {
    printf '\n%s\n' "$1" >&2
    pause
    exit 1
}

PYTHON="${CHAT_TREE_PYTHON:-python3}"
if ! command -v "$PYTHON" >/dev/null 2>&1; then
    cat >&2 <<'EOF'
未找到 Python 3。
请先安装 Python 3.10 或更高版本：https://www.python.org/downloads/macos/
安装完成后，重新双击 start.command。
EOF
    pause
    exit 1
fi

if ! "$PYTHON" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' >/dev/null 2>&1; then
    printf '需要 Python 3.10 或更高版本，当前是：' >&2
    "$PYTHON" --version >&2 || true
    pause
    exit 1
fi

if [ ! -f app.py ]; then
    fail "未找到 app.py。请先将压缩包完整解压，再双击解压后文件夹里的 start.command。"
fi

VENV_DIR="$PWD/.venv"
VENV_PY="$VENV_DIR/bin/python"
if [ ! -x "$VENV_PY" ]; then
    printf '首次运行：正在创建 Python 虚拟环境 .venv …\n'
    "$PYTHON" -m venv "$VENV_DIR" || fail "创建虚拟环境失败。请确认 Python 自带 venv 与 pip，或重新安装 python.org 的 Python 3.10+。"
fi

if ! "$VENV_PY" -c 'import requests' >/dev/null 2>&1; then
    printf '首次运行：正在安装 requests（需要联网，通常几秒钟）…\n'
    "$VENV_PY" -m pip install --disable-pip-version-check -r requirements.txt || fail "依赖安装失败。请检查网络后重新双击 start.command。"
fi

printf '正在启动问枝…浏览器会自动打开；按 Control+C 可停止。\n'
"$VENV_PY" app.py --open-browser "$@"
status=$?
if [ "$status" -ne 0 ]; then
    printf '\n问枝未能启动（退出码 %s）。\n' "$status" >&2
    pause
fi
exit "$status"
