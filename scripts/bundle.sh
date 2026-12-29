#!/usr/bin/env bash
# Builds a self-contained KinoForge: its own Python, Blender engine and launcher. Output in dist/.
set -euo pipefail
cd "$(dirname "$0")/.."
VERSION=$(sed -n 's/^version = "\(.*\)"/\1/p' pyproject.toml)
OS=$(uname -s)
rm -rf build && mkdir -p build dist
uv build --wheel -o dist -q
WHEEL="dist/kinoforge-$VERSION-py3-none-any.whl"

UV_PYTHON_INSTALL_DIR="$PWD/build/py" uv python install 3.13 --no-bin -q
if [ "$OS" = Darwin ]; then
  APP=build/KinoForge.app
  mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
  HOME_DIR="$APP/Contents/Resources"
else
  APP=build/KinoForge
  mkdir -p "$APP"
  HOME_DIR="$APP"
fi
# the first entry may be a version alias (symlink): copy the real folder
SRC=$(find build/py -maxdepth 1 -type d -name 'cpython-3.13*' | head -1)
mv "$SRC" "$HOME_DIR/python"
PY="$HOME_DIR/python/bin/python3.13"
EXTRA=""; [ "$OS" = Darwin ] && EXTRA="[desktop]"
uv pip install -q --python "$PY" --break-system-packages --link-mode copy "$WHEEL$EXTRA"
rm -rf "$HOME_DIR"/python/lib/python3.13/{test,idlelib,ensurepip} "$HOME_DIR/python/share"
find "$HOME_DIR/python" -name __pycache__ -type d -prune -exec rm -rf {} +

if [ "$OS" = Darwin ]; then
  cat > "$APP/Contents/MacOS/kinoforge" <<'L'
#!/bin/bash
F="$0"; while [ -L "$F" ]; do T=$(readlink "$F"); case "$T" in /*) F="$T";; *) F="$(dirname "$F")/$T";; esac; done
D="$(cd "$(dirname "$F")/.." && pwd)"
export KINOFORGE_EXE="$D/MacOS/kinoforge" PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1
unset PYTHONHOME PYTHONPATH
[ $# -eq 0 ] && set -- app
exec "$D/Resources/python/bin/python3.13" -m kinoforge "$@"
L
  cat > "$APP/Contents/Info.plist" <<P
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleName</key><string>KinoForge</string>
<key>CFBundleIdentifier</key><string>io.github.ev-od.kinoforge</string>
<key>CFBundleVersion</key><string>$VERSION</string>
<key>CFBundleShortVersionString</key><string>$VERSION</string>
<key>CFBundleExecutable</key><string>kinoforge</string>
<key>CFBundleIconFile</key><string>icon</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>LSMinimumSystemVersion</key><string>13.0</string>
<key>NSHighResolutionCapable</key><true/>
</dict></plist>
P
  I=build/icon.iconset; mkdir -p $I
  for s in 16 32 128 256 512; do
    sips -z $s $s scripts/icon.png --out $I/icon_${s}x$s.png >/dev/null
    sips -z $((s*2)) $((s*2)) scripts/icon.png --out $I/icon_${s}x$s@2x.png >/dev/null
  done
  iconutil -c icns $I -o "$APP/Contents/Resources/icon.icns"
  chmod +x "$APP/Contents/MacOS/kinoforge"
  codesign --force -s - "$APP" 2>/dev/null
  OUT=dist/KinoForge-macos-arm64.zip; rm -f $OUT
  ditto -c -k --keepParent "$APP" $OUT
  RUN="$APP/Contents/MacOS/kinoforge"
else
  cat > "$APP/kinoforge" <<'L'
#!/usr/bin/env bash
D="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
export KINOFORGE_EXE="$D/kinoforge" PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1
unset PYTHONHOME PYTHONPATH
[ $# -eq 0 ] && set -- app
exec "$D/python/bin/python3.13" -m kinoforge "$@"
L
  chmod +x "$APP/kinoforge"
  cp README.md LICENSE "$APP/"
  OUT=dist/KinoForge-linux-x86_64.tar.gz
  tar -C build -czf $OUT KinoForge
  RUN="$APP/kinoforge"
fi
ls -lh $OUT
KINOFORGE_HOME=$(mktemp -d) "$RUN" doctor
