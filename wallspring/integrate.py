"""Desktop integration for the AppImage build.

On each launch from an AppImage, Wallspring (re)writes its app-grid entry, icon and
systemd user timer so they point at the AppImage's current location.
`Wallspring.AppImage --cli uninstall` removes them again.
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
EXTENSION_UUID = "wallspring@hfzwhd.github.io"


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
        "cli": _data_home() / "wallspring" / "bin" / "wallspring-cli",
    }


def extension_dir() -> Path:
    return _data_home() / "gnome-shell" / "extensions" / EXTENSION_UUID


def _extension_source() -> Path | None:
    """The bundled extension: next to the wallspring package (AppImage, install.sh, git checkout)."""
    here = Path(__file__).resolve().parent.parent
    for p in (here / "extension" / EXTENSION_UUID, here.parent / "extension" / EXTENSION_UUID):
        if (p / "metadata.json").exists():
            return p
    return None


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


def cli_wrapper(appimage: str | None) -> str:
    """A small script the top-bar extension runs for every change."""
    if appimage:
        cmd = f"exec {_sh_quote(appimage)} --cli \"$@\""
    else:
        pkg_parent = str(Path(__file__).resolve().parent.parent)
        cmd = (f"PYTHONPATH={_sh_quote(pkg_parent)}${{PYTHONPATH:+:$PYTHONPATH}} "
               f"exec {_sh_quote(sys.executable)} -m wallspring.cli \"$@\"")
    return f"#!/bin/sh\n# Written by Wallspring; used by its GNOME top-bar extension.\n{cmd}\n"


def _sh_quote(s: str) -> str:
    return "'" + s.replace("'", "'\\''") + "'"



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
    changed |= install_extension(appimage)
    return changed or changed_units


def install_extension(appimage: str | None = None) -> bool:
    """Install the top-bar extension and the script it runs. Returns True if anything changed.

    The extension is turned on only the first time it is installed, so turning it off in
    the Extensions app sticks. GNOME Shell loads a new extension at the next login.
    """
    p = paths()
    changed = _write_if_changed(p["cli"], cli_wrapper(appimage))
    os.chmod(p["cli"], 0o755)
    src = _extension_source()
    if src is None:
        return changed
    dest = extension_dir()
    first_time = not (dest / "metadata.json").exists()
    for f in sorted(src.rglob("*")):
        if f.is_file():
            changed |= _write_if_changed(dest / f.relative_to(src), f.read_bytes())
    if first_time:
        enable_extension()
    return changed


def _gsettings_list(key: str) -> list[str] | None:
    if not shutil.which("gsettings"):
        return None
    r = subprocess.run(["gsettings", "get", "org.gnome.shell", key], capture_output=True, text=True,
                       env=host_env())
    if r.returncode != 0:
        return None
    import ast
    text = r.stdout.strip()
    if text.startswith("@as "):
        text = text[4:]
    try:
        return list(ast.literal_eval(text))
    except (ValueError, SyntaxError):
        return None


def _gsettings_set_list(key: str, values: list[str]) -> None:
    _run("gsettings", "set", "org.gnome.shell", key, "[" + ", ".join(repr(v) for v in values) + "]")


def enable_extension() -> None:
    """Turn the extension on now if GNOME Shell already knows it, and for every later login."""
    _run("gnome-extensions", "enable", EXTENSION_UUID)
    enabled = _gsettings_list("enabled-extensions")
    if enabled is not None and EXTENSION_UUID not in enabled:
        _gsettings_set_list("enabled-extensions", enabled + [EXTENSION_UUID])
    disabled = _gsettings_list("disabled-extensions")
    if disabled and EXTENSION_UUID in disabled:
        _gsettings_set_list("disabled-extensions", [d for d in disabled if d != EXTENSION_UUID])


def set_file_icon(appimage: str, icon: Path) -> None:
    """Show the Wallspring icon on the AppImage file in Files (Nautilus).

    Files can't read the icon inside an AppImage, so it shows a generic one. GNOME's
    per-file metadata::custom-icon attribute fixes that without touching the file.
    """
    _run("gio", "set", "-t", "string", appimage, "metadata::custom-icon", icon.as_uri())


def uninstall(appimage: str | None = None) -> None:
    _run("systemctl", "--user", "disable", "--now", "wallspring.timer")
    _run("gnome-extensions", "disable", EXTENSION_UUID)
    enabled = _gsettings_list("enabled-extensions")
    if enabled and EXTENSION_UUID in enabled:
        _gsettings_set_list("enabled-extensions", [e for e in enabled if e != EXTENSION_UUID])
    shutil.rmtree(extension_dir(), ignore_errors=True)
    if appimage:
        _run("gio", "set", "-t", "unset", appimage, "metadata::custom-icon")
    for path in paths().values():
        try:
            path.unlink()
        except FileNotFoundError:
            pass
    _run("systemctl", "--user", "daemon-reload")
    _run("update-desktop-database", str(paths()["desktop"].parent))
