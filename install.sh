#!/usr/bin/env bash
# Install Wallspring for the current user (no root needed, except for missing system packages).
set -euo pipefail

SRC="$(cd "$(dirname "$0")" && pwd)"
LIB="$HOME/.local/share/wallspring/lib"
BIN="$HOME/.local/bin"
APPS="$HOME/.local/share/applications"
ICONS="$HOME/.local/share/icons/hicolor/scalable/apps"
UNITS="$HOME/.config/systemd/user"

if [[ "${1:-}" == "--uninstall" ]]; then
  systemctl --user disable --now wallspring.timer 2>/dev/null || true
  "$BIN/wallspring-cli" uninstall >/dev/null 2>&1 || true
  rm -rf "$LIB" "$BIN/wallspring" "$BIN/wallspring-cli" \
    "$APPS/io.github.hfzwhd.Wallspring.desktop" "$ICONS/io.github.hfzwhd.Wallspring.svg" \
    "$UNITS/wallspring.service" "$UNITS/wallspring.timer"
  systemctl --user daemon-reload 2>/dev/null || true
  echo "Wallspring removed. Your settings (~/.config/wallspring) and photos were kept."
  exit 0
fi

missing=()
python3 -c 'import gi; gi.require_version("Gtk","4.0"); gi.require_version("Adw","1")' 2>/dev/null \
  || missing+=(python3-gi gir1.2-gtk-4.0 gir1.2-adw-1)
python3 -c 'import gi; gi.require_version("Secret","1")' 2>/dev/null || missing+=(gir1.2-secret-1)
if (( ${#missing[@]} )); then
  echo "Installing system packages: ${missing[*]}"
  sudo apt-get install -y "${missing[@]}"
fi

mkdir -p "$LIB" "$BIN" "$APPS" "$ICONS" "$UNITS"
rm -rf "$LIB/wallspring" "$LIB/extension"
cp -r "$SRC/wallspring" "$SRC/extension" "$LIB/"
find "$LIB" -name __pycache__ -prune -exec rm -rf {} +

for name in wallspring:app wallspring-cli:cli; do
  cmd="${name%%:*}"; mod="${name##*:}"
  cat > "$BIN/$cmd" <<SH
#!/usr/bin/env python3
import sys
sys.path.insert(0, "$LIB")
from wallspring.$mod import main
sys.exit(main())
SH
  chmod +x "$BIN/$cmd"
done

cp "$SRC/data/io.github.hfzwhd.Wallspring.desktop" "$APPS/"
cp "$SRC/data/icons/io.github.hfzwhd.Wallspring.svg" "$ICONS/"
cp "$SRC/data/systemd/wallspring.service" "$SRC/data/systemd/wallspring.timer" "$UNITS/"
update-desktop-database "$APPS" 2>/dev/null || true
gtk-update-icon-cache -q "$HOME/.local/share/icons/hicolor" 2>/dev/null || true
systemctl --user daemon-reload
systemctl --user enable --now wallspring.timer
"$BIN/wallspring-cli" setup >/dev/null || true   # adds the top-bar extension

echo "Wallspring installed. Open it from the app grid, or run: wallspring"
echo "Log out and back in once to see Wallspring and its countdown in the top bar."
case ":$PATH:" in *":$BIN:"*) ;; *) echo "Note: add $BIN to your PATH to use wallspring-cli in a terminal.";; esac
