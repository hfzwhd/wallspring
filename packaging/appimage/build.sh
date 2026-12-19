#!/usr/bin/env bash
# Build the Wallspring AppImage: a small installer that puts the Wallspring top-bar
# popup (a GNOME Shell add-on) in place and turns it on. It bundles no libraries.
#
# Usage: packaging/appimage/build.sh
# Output: dist/Wallspring-<version>-x86_64.AppImage and dist/wallspring@hfzwhd.github.io.zip
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
HERE="$ROOT/packaging/appimage"
BUILD="${BUILD:-$ROOT/build/appimage}"
APPDIR="$BUILD/AppDir"
DIST="$ROOT/dist"
ARCH=x86_64
UUID="wallspring@hfzwhd.github.io"
EXT="$ROOT/extension/$UUID"
VERSION="$(sed -n 's/.*"version-name": *"\([^"]*\)".*/\1/p' "$EXT/metadata.json")"

rm -rf "$BUILD"
mkdir -p "$APPDIR" "$DIST"

echo "==> Wallspring $VERSION"
cp -r "$EXT" "$APPDIR/$UUID"
install -m755 "$HERE/AppRun" "$APPDIR/AppRun"
cp "$ROOT/data/icons/io.github.hfzwhd.Wallspring.svg" "$APPDIR/io.github.hfzwhd.Wallspring.svg"
cp "$ROOT/data/icons/io.github.hfzwhd.Wallspring.svg" "$APPDIR/.DirIcon"
cat > "$APPDIR/io.github.hfzwhd.Wallspring.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Wallspring
Comment=Put Wallspring's wallpaper popup in the GNOME top bar
Exec=AppRun
Icon=io.github.hfzwhd.Wallspring
Terminal=false
Categories=Utility;
DESKTOP

echo "==> Add-on zip (for gnome-extensions install)"
rm -f "$DIST/$UUID.zip"
(cd "$EXT" && zip -qr "$DIST/$UUID.zip" .)

echo "==> AppImage"
TOOL="$BUILD/appimagetool"
curl -fsSL -o "$TOOL" \
  "https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-$ARCH.AppImage"
chmod +x "$TOOL"
OUT="$DIST/Wallspring-$VERSION-$ARCH.AppImage"
ARCH=$ARCH "$TOOL" --appimage-extract-and-run --no-appstream "$APPDIR" "$OUT"
echo "Built $OUT ($(du -h "$OUT" | cut -f1))"
