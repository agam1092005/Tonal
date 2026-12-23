#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"
echo "[tonal-macos] Building release binary..."
swift build -c release

APP_DIR="TonalAI.app"
rm -rf "$APP_DIR"
mkdir -p "$APP_DIR/Contents/MacOS" "$APP_DIR/Contents/Resources"

cp ".build/release/TonalBar" "$APP_DIR/Contents/MacOS/TonalBar"
cp "Info.plist" "$APP_DIR/Contents/Info.plist"
chmod +x "$APP_DIR/Contents/MacOS/TonalBar"

echo "[tonal-macos] Ad-hoc signing app bundle..."
codesign --force --deep --sign - "$APP_DIR" >/dev/null 2>&1 || true

echo "[tonal-macos] Built: $(pwd)/$APP_DIR"
