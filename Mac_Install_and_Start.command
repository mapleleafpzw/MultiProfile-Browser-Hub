#!/bin/bash
cd "$(dirname "$0")"
APP_DIR="$(pwd)"

echo "========================================================"
echo "         MultiProfile Browser Hub (macOS)"
echo "========================================================"
echo ""

if command -v xattr >/dev/null 2>&1; then
    xattr -dr com.apple.quarantine "$APP_DIR" >/dev/null 2>&1 || true
fi

PY_BIN=""
CANDIDATES=(
    "/opt/homebrew/bin/python3"
    "/usr/local/bin/python3"
    "/Library/Frameworks/Python.framework/Versions/3.13/bin/python3"
    "/Library/Frameworks/Python.framework/Versions/3.12/bin/python3"
    "/Library/Frameworks/Python.framework/Versions/3.11/bin/python3"
    "/Library/Frameworks/Python.framework/Versions/3.10/bin/python3"
    "/Library/Frameworks/Python.framework/Versions/Current/bin/python3"
    "$HOME/.pyenv/shims/python3"
)

for cand in "${CANDIDATES[@]}"; do
    if [ -x "$cand" ]; then
        PY_BIN="$cand"
        break
    fi
done

if [ -z "$PY_BIN" ]; then
    SYS_PY="$(command -v python3 2>/dev/null || true)"
    if [ -n "$SYS_PY" ]; then
        if [ "$SYS_PY" != "/usr/bin/python3" ] || xcode-select -p >/dev/null 2>&1; then
            PY_BIN="$SYS_PY"
        fi
    fi
fi

if [ -z "$PY_BIN" ] && command -v brew >/dev/null 2>&1; then
    echo "[*] Installing python@3.12 via Homebrew..."
    brew install python@3.12 || true
    for cand in "/opt/homebrew/bin/python3" "/usr/local/bin/python3"; do
        [ -x "$cand" ] && PY_BIN="$cand" && break
    done
fi

if [ -z "$PY_BIN" ]; then
    echo "[Error] Python 3 not found. Please install Python 3 from https://www.python.org/downloads/macos/ or via 'brew install python'."
    open "https://www.python.org/downloads/macos/" >/dev/null 2>&1 || true
    read -p "Press Enter to exit..."
    exit 1
fi

echo "[1/4] Python: $PY_BIN ($($PY_BIN --version 2>&1))"

VENV_DIR="$APP_DIR/runtime_mac"
VENV_PY="$VENV_DIR/bin/python3"

if [ ! -x "$VENV_PY" ]; then
    echo "[2/4] Creating isolated virtualenv runtime_mac..."
    "$PY_BIN" -m venv "$VENV_DIR" || exit 1
else
    echo "[2/4] Virtualenv runtime_mac ready."
fi

if ! "$VENV_PY" -c "import fastapi, uvicorn, pydantic, pyotp" >/dev/null 2>&1; then
    echo "[3/4] Installing dependencies..."
    "$VENV_PY" -m pip install --upgrade pip >/dev/null 2>&1 || true
    "$VENV_PY" -m pip install --default-timeout=25 -r "$APP_DIR/requirements.txt" ||     "$VENV_PY" -m pip install --default-timeout=30 -i https://pypi.tuna.tsinghua.edu.cn/simple -r "$APP_DIR/requirements.txt" || exit 1
else
    echo "[3/4] Dependencies verified."
fi

DESKTOP_APP="$HOME/Desktop/MultiProfile Browser Hub.app"
echo "[4/4] Creating Desktop app: $DESKTOP_APP"
mkdir -p "$DESKTOP_APP/Contents/MacOS" "$DESKTOP_APP/Contents/Resources"

cat > "$DESKTOP_APP/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleName</key><string>MultiProfile Browser Hub</string>
    <key>CFBundleDisplayName</key><string>MultiProfile Browser Hub</string>
    <key>CFBundleIdentifier</key><string>io.github.multiprofile.browserhub</string>
    <key>CFBundleVersion</key><string>1.0.0</string>
    <key>CFBundleExecutable</key><string>launch</string>
    <key>CFBundlePackageType</key><string>APPL</string>
    <key>CFBundleIconFile</key><string>AppIcon</string>
    <key>NSHighResolutionCapable</key><true/>
</dict>
</plist>
EOF

cat > "$DESKTOP_APP/Contents/MacOS/launch" <<EOF
#!/bin/bash
cd "$APP_DIR"
exec "$VENV_PY" "$APP_DIR/app_runner.py"
EOF
chmod +x "$DESKTOP_APP/Contents/MacOS/launch" "$APP_DIR/start_mac.sh" "$APP_DIR/Mac_Install_and_Start.command" 2>/dev/null || true

if [ -f "$APP_DIR/static/app_icon.png" ] && command -v iconutil >/dev/null 2>&1 && command -v sips >/dev/null 2>&1; then
    ICONSET_DIR="/tmp/mpbh_icon_$$.iconset"
    mkdir -p "$ICONSET_DIR"
    sips -z 16 16   "$APP_DIR/static/app_icon.png" --out "$ICONSET_DIR/icon_16x16.png" >/dev/null 2>&1 || true
    sips -z 32 32   "$APP_DIR/static/app_icon.png" --out "$ICONSET_DIR/icon_16x16@2x.png" >/dev/null 2>&1 || true
    sips -z 32 32   "$APP_DIR/static/app_icon.png" --out "$ICONSET_DIR/icon_32x32.png" >/dev/null 2>&1 || true
    sips -z 64 64   "$APP_DIR/static/app_icon.png" --out "$ICONSET_DIR/icon_32x32@2x.png" >/dev/null 2>&1 || true
    sips -z 128 128 "$APP_DIR/static/app_icon.png" --out "$ICONSET_DIR/icon_128x128.png" >/dev/null 2>&1 || true
    sips -z 256 256 "$APP_DIR/static/app_icon.png" --out "$ICONSET_DIR/icon_128x128@2x.png" >/dev/null 2>&1 || true
    sips -z 256 256 "$APP_DIR/static/app_icon.png" --out "$ICONSET_DIR/icon_256x256.png" >/dev/null 2>&1 || true
    iconutil -c icns "$ICONSET_DIR" -o "$DESKTOP_APP/Contents/Resources/AppIcon.icns" >/dev/null 2>&1 || true
    rm -rf "$ICONSET_DIR"
fi

echo ""
echo "[OK] Ready! Launching MultiProfile Browser Hub..."
exec "$VENV_PY" "$APP_DIR/app_runner.py"
