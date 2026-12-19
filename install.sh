#!/usr/bin/env bash
# Install Wallspring from a source checkout. Does the same as double-clicking the AppImage.
#   ./install.sh               install or update, and turn it on
#   ./install.sh --uninstall   remove it (settings, history and photos are kept)
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
cp -r "$SRC/extension/wallspring@hfzwhd.github.io" "$SRC/packaging/appimage/AppRun" "$TMP/"
"$TMP/AppRun" "$@"
