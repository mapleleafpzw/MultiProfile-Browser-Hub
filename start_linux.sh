#!/bin/bash
set -e
cd "$(dirname "$0")"
APP_DIR="$(pwd)"
VENV_DIR="$APP_DIR/.venv"
VENV_PY="$VENV_DIR/bin/python3"

if [ ! -x "$VENV_PY" ]; then
    echo "[*] Creating local Python virtualenv (.venv)..."
    python3 -m venv "$VENV_DIR"
fi

if ! "$VENV_PY" -c "import fastapi, uvicorn, pydantic, pyotp" >/dev/null 2>&1; then
    echo "[*] Installing dependencies..."
    "$VENV_PY" -m pip install -r "$APP_DIR/requirements.txt" ||     "$VENV_PY" -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple -r "$APP_DIR/requirements.txt"
fi

exec "$VENV_PY" "$APP_DIR/app_runner.py"
