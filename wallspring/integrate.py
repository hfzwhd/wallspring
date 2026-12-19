"""Desktop integration.

On each launch from an AppImage, Wallspring (re)writes its app-grid entry, icon,
start-at-login entry and systemd user timer so they point at the AppImage's current
location. `Wallspring.AppImage --cli uninstall` removes them again.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from . import APP_ID, APP_NAME
from .hostenv import host_env

HOME = Path.home()
OLD_EXTENSION_UUID = "wallspring@hfzwhd.github.io"  # an unreleased top-bar extension; removed if found


def _data_home() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME", HOME / ".local" / "share"))


def _config_home() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME", HOME / ".config"))


def paths() -> dict[str, Path]:
    return {
        "desktop": _data_home() / "applications" / f"{APP_ID}.desktop",
        "icon": _data_home() / "icons" / "hicolor" / "scalable" / "apps" / f"{APP_ID}.svg",
        "service": _config_home() / "systemd" / "user" / "wallspring.service",
        "timer": _config_home() / "systemd" / "user" / "wallspring.timer",
        "autostart": _config_home() / "autostart" / f"{APP_ID}.desktop",
    }


def _quote(path: str) -> str:
    """Quote a path for a .desktop Exec line or a systemd ExecStart line."""
    escaped = path.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%")
    return f'"{escaped}"'


def desktop_entry(appimage: str) -> str:
    exe = _quote(appimage)
    return f"""[Desktop Entry]
Type=Application
Name={APP_NAME}
Comment=Fresh desktop wallpapers from Unsplash, Bing, NASA and Wallhaven
Exec={exe}
Icon={APP_ID}
Terminal=false
Categories=GNOME;GTK;Utility;Graphics;
Keywords=wallpaper;background;photo;unsplash;bing;nasa;
StartupNotify=true
StartupWMClass={APP_ID}
X-AppImage-Path={appimage}
Actions=next;preferences;

[Desktop Action next]
Name=Next Wallpaper
Exec={exe} --cli next

[Desktop Action preferences]
Name=Preferences
Exec={exe} --preferences
"""


def app_command(appimage: str | None) -> str:
    """Exec line that starts the app (quoted for .desktop files)."""
    if appimage:
        return _quote(appimage)
    exe = shutil.which("wallspring")
    if exe:
        return _quote(exe)
    pkg_parent = str(Path(__file__).resolve().parent.parent)
    return f"env {_quote('PYTHONPATH=' + pkg_parent)} {_quote(sys.executable)} -m wallspring.app"


def autostart_entry(appimage: str | None) -> str:
    return f"""[Desktop Entry]
Type=Application
Name={APP_NAME}
Comment=Keep Wallspring and its countdown in the top bar
Exec={app_command(appimage)} --background
Icon={APP_ID}
Terminal=false
NoDisplay=true
X-GNOME-Autostart-enabled=true
"""


def set_autostart(on: bool, appimage: str | None) -> None:
    """Start Wallspring in the top bar at login, or stop doing so."""
    path = paths()["autostart"]
    if on:
        _write_if_changed(path, autostart_entry(appimage))
    else:
        try:
            path.unlink()
        except FileNotFoundError:
            pass


def service_unit(appimage: str) -> str:
    return f"""[Unit]
Description=Wallspring: change the wallpaper when it is due
After=graphical-session.target

[Service]
Type=oneshot
ExecStart={_quote(appimage)} --cli tick
"""


TIMER_UNIT = """[Unit]
Description=Wallspring wallpaper check
PartOf=graphical-session.target

[Timer]
OnStartupSec=1min
OnCalendar=*:0/15
Persistent=true

[Install]
WantedBy=timers.target
"""


def _write_if_changed(path: Path, content: str | bytes) -> bool:
    data = content.encode() if isinstance(content, str) else content
    try:
        if path.read_bytes() == data:
            return False
    except FileNotFoundError:
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)
    return True


def _icon_source() -> Path | None:
    appdir = os.environ.get("APPDIR")
    if appdir:
        p = Path(appdir) / f"{APP_ID}.svg"
        if p.exists():
            return p
    return None


def _run(*cmd: str) -> None:
    if shutil.which(cmd[0]):
        subprocess.run(list(cmd), capture_output=True, env=host_env())


def install(appimage: str) -> bool:
    """Point the app-grid entry and timer at this AppImage. Returns True if anything changed."""
    p = paths()
    changed_units = _write_if_changed(p["service"], service_unit(appimage))
    changed_units |= _write_if_changed(p["timer"], TIMER_UNIT)
    changed = _write_if_changed(p["desktop"], desktop_entry(appimage))
    icon = _icon_source()
    if icon:
        changed |= _write_if_changed(p["icon"], icon.read_bytes())
    if changed:
        _run("update-desktop-database", str(p["desktop"].parent))
    if p["icon"].exists():
        set_file_icon(appimage, p["icon"])
    if changed_units:
        _run("systemctl", "--user", "daemon-reload")
    remove_old_extension()
    return changed or changed_units


def remove_old_extension() -> None:
    """Remove the GNOME Shell extension that a test build installed; the app has its own tray icon."""
    folder = _data_home() / "gnome-shell" / "extensions" / OLD_EXTENSION_UUID
    if folder.exists():
        _run("gnome-extensions", "disable", OLD_EXTENSION_UUID)
        shutil.rmtree(folder, ignore_errors=True)
    shutil.rmtree(_data_home() / "wallspring" / "bin", ignore_errors=True)


def set_file_icon(appimage: str, icon: Path) -> None:
    """Show the Wallspring icon on the AppImage file in Files (Nautilus).

    Files can't read the icon inside an AppImage, so it shows a generic one. GNOME's
    per-file metadata::custom-icon attribute fixes that without touching the file.
    """
    _run("gio", "set", "-t", "string", appimage, "metadata::custom-icon", icon.as_uri())


def uninstall(appimage: str | None = None) -> None:
    _run("systemctl", "--user", "disable", "--now", "wallspring.timer")
    remove_old_extension()
    if appimage:
        _run("gio", "set", "-t", "unset", appimage, "metadata::custom-icon")
    for path in paths().values():
        try:
            path.unlink()
        except FileNotFoundError:
            pass
    _run("systemctl", "--user", "daemon-reload")
    _run("update-desktop-database", str(paths()["desktop"].parent))
