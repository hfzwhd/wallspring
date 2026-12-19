#!/usr/bin/env bash
# Build Wallspring-x86_64.AppImage on Ubuntu 24.04 (x86_64).
#
# Python 3.12, PyGObject, GTK 4 and libadwaita are taken from Ubuntu 24.04 packages and
# bundled. Low-level libraries every desktop has (glibc, X11/Wayland, GL, fonts) come
# from the host, as the AppImage project recommends.
#
# Usage: packaging/appimage/build.sh            (needs apt, dpkg-deb and network)
# Output: dist/Wallspring-<version>-x86_64.AppImage
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
HERE="$ROOT/packaging/appimage"
BUILD="${BUILD:-$ROOT/build/appimage}"
APPDIR="$BUILD/AppDir"
DEBS="$BUILD/debs"
DIST="$ROOT/dist"
ARCH=x86_64
VERSION="$(python3 -c "import sys; sys.path.insert(0, '$ROOT'); import wallspring; print(wallspring.__version__)")"
TRIPLET=x86_64-linux-gnu

ROOTS=(python3.12-minimal libpython3.12-minimal libpython3.12-stdlib python3-gi
       gir1.2-gtk-4.0 gir1.2-adw-1 gir1.2-secret-1 gir1.2-gdkpixbuf-2.0
       librsvg2-common dconf-gsettings-backend)

# Packages the host desktop always provides, or that are not needed at run time.
EXCLUDE_RE='^(adduser|cdebconf|dbus.*|debconf|dpkg|fontconfig.*|fonts-.*|gcc-[0-9]+-base|gtk-update-icon-cache|humanity-icon-theme|ubuntu-mono|adwaita-icon-theme|hicolor-icon-theme|init-system-helpers|lsb-base|mount|netbase|passwd|procps|readline-common|shared-mime-info|systemd.*|sysvinit-utils|tar|tzdata|x11-common|xfonts-.*|xkb-data|media-types|python3|python3-minimal|libpython3-stdlib|dconf-service|libapparmor1|libaudit.*|libblkid1|libc6|libcap.*|libcrypt1|libcryptsetup.*|libdebian-installer.*|libdevmapper.*|libfdisk1|libgl.*|libgles.*|libegl.*|libvulkan.*|libwayland-.*|libx11-.*|libxau6|libxcb.*|libxdmcp6|libxext6|libxfixes3|libxi6|libxinerama1|libxrandr2|libxrender1|libxcursor1|libxdamage1|libxft2|libxkbcommon.*|libfontconfig1|libfontenc1|libfreetype6|libharfbuzz0b|libgcc-s1|libstdc\+\+6|libkmod2|libmount1|libpam.*|libproc2-.*|libseccomp2|libselinux1|libsemanage.*|libsepol2|libsystemd.*|libudev1|libncursesw6|libtinfo6|libnewt.*|libslang2|libtextwrap1|libreadline.*|zlib1g|libexpat1|libuuid1|libdbus-1-3|libargon2-1|libcap-ng0|libacl1|libsmartcols1|libjson-c5|libbsd0|libmd0)$'

rm -rf "$BUILD"
mkdir -p "$APPDIR" "$DEBS" "$DIST"

echo "==> Resolving packages"
apt-cache depends --recurse --no-recommends --no-suggests --no-conflicts --no-breaks \
    --no-replaces --no-enhances "${ROOTS[@]}" 2>/dev/null \
  | grep -v '^[ <]' | sort -u | grep -Ev "$EXCLUDE_RE" > "$BUILD/packages.txt"
echo "    $(wc -l < "$BUILD/packages.txt") packages"

echo "==> Downloading"
(cd "$DEBS" && xargs -a "$BUILD/packages.txt" apt-get download -q >/dev/null)

echo "==> Extracting"
for deb in "$DEBS"/*.deb; do dpkg-deb -x "$deb" "$APPDIR"; done
# Ubuntu splits /lib and /usr/lib; keep everything under usr/.
if [[ -d "$APPDIR/lib" && ! -L "$APPDIR/lib" ]]; then
  cp -a "$APPDIR/lib/." "$APPDIR/usr/lib/" && rm -rf "$APPDIR/lib"
fi

echo "==> Trimming"
rm -rf "$APPDIR"/usr/share/{doc,man,info,lintian,bug,locale} "$APPDIR"/etc "$APPDIR"/var \
       "$APPDIR"/usr/lib/python3.12/{test,idlelib,tkinter,turtledemo,ensurepip,lib2to3} \
       "$APPDIR"/usr/lib/$TRIPLET/gtk-4.0/4.0.0/media \
       "$APPDIR"/usr/lib/python3.12/sitecustomize.py
find "$APPDIR" -name '__pycache__' -prune -exec rm -rf {} +

echo "==> Adding Wallspring"
mkdir -p "$APPDIR/usr/share/wallspring"
cp -r "$ROOT/wallspring" "$ROOT/extension" "$APPDIR/usr/share/wallspring/"
find "$APPDIR/usr/share/wallspring" -name '__pycache__' -prune -exec rm -rf {} +
install -Dm644 "$ROOT/data/icons/io.github.hfzwhd.Wallspring.svg" \
  "$APPDIR/usr/share/icons/hicolor/scalable/apps/io.github.hfzwhd.Wallspring.svg"
cp "$ROOT/data/icons/io.github.hfzwhd.Wallspring.svg" "$APPDIR/io.github.hfzwhd.Wallspring.svg"
cp "$ROOT/data/icons/io.github.hfzwhd.Wallspring.svg" "$APPDIR/.DirIcon"
sed -e 's/^Exec=wallspring-cli next/Exec=AppRun --cli next/' -e 's/^Exec=wallspring$/Exec=AppRun/' \
  -e 's/^Exec=wallspring --preferences/Exec=AppRun --preferences/' \
  "$ROOT/data/io.github.hfzwhd.Wallspring.desktop" > "$APPDIR/io.github.hfzwhd.Wallspring.desktop"
install -Dm644 "$APPDIR/io.github.hfzwhd.Wallspring.desktop" \
  "$APPDIR/usr/share/applications/io.github.hfzwhd.Wallspring.desktop"
install -Dm755 "$HERE/AppRun" "$APPDIR/AppRun"

echo "==> Caches"
LIBS="$APPDIR/usr/lib/$TRIPLET"
LD_LIBRARY_PATH="$LIBS" GDK_PIXBUF_MODULEDIR="$LIBS/gdk-pixbuf-2.0/2.10.0/loaders" \
  "$LIBS/gdk-pixbuf-2.0/gdk-pixbuf-query-loaders" \
  | sed "s|$APPDIR|@APPDIR@|g" > "$LIBS/gdk-pixbuf-2.0/2.10.0/loaders.cache.in"
glib-compile-schemas "$APPDIR/usr/share/glib-2.0/schemas"

echo "==> Checking the bundle starts"
"$APPDIR/AppRun" --cli --version

if [[ "${SKIP_PACK:-0}" == 1 ]]; then
  echo "AppDir ready at $APPDIR (packing skipped)"; exit 0
fi

echo "==> Packing"
TOOL="$BUILD/appimagetool"
curl -fsSL -o "$TOOL" \
  "https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-$ARCH.AppImage"
chmod +x "$TOOL"
OUT="$DIST/Wallspring-$VERSION-$ARCH.AppImage"
ARCH=$ARCH "$TOOL" --appimage-extract-and-run --no-appstream "$APPDIR" "$OUT"
echo "Built $OUT ($(du -h "$OUT" | cut -f1))"
