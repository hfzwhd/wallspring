"""Desktop integration for the AppImage build.

On each launch from an AppImage, Wallspring (re)writes its app-grid entry, icon and
systemd user timer so they point at the AppImage's current location.
`Wallspring.AppImage --cli uninstall` removes them again.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from . import APP_ID, APP_NAME
from .hostenv import host_env

HOME = Path.home()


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
Actions=next;

[Desktop Action next]
Name=Next Wallpaper
Exec={exe} --cli next
"""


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
    return changed or changed_units


def set_file_icon(appimage: str, icon: Path) -> None:
    """Show the Wallspring icon on the AppImage file in Files (Nautilus).

    Files can't read the icon inside an AppImage, so it shows a generic one. GNOME's
    per-file metadata::custom-icon attribute fixes that without touching the file.
    """
    _run("gio", "set", "-t", "string", appimage, "metadata::custom-icon", icon.as_uri())


def uninstall(appimage: str | None = None) -> None:
    _run("systemctl", "--user", "disable", "--now", "wallspring.timer")
    if appimage:
        _run("gio", "set", "-t", "unset", appimage, "metadata::custom-icon")
    for path in paths().values():
        try:
            path.unlink()
        except FileNotFoundError:
            pass
    _run("systemctl", "--user", "daemon-reload")
    _run("update-desktop-database", str(paths()["desktop"].parent))
