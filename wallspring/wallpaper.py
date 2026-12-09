"""Apply a wallpaper on GNOME through gsettings."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from .hostenv import host_env

BG = "org.gnome.desktop.background"
LOCK = "org.gnome.desktop.screensaver"


class WallpaperError(Exception):
    pass


def _gsettings(schema: str, key: str, value: str) -> None:
    if not shutil.which("gsettings"):
        raise WallpaperError("gsettings was not found. Is this a GNOME desktop?")
    r = subprocess.run(["gsettings", "set", schema, key, value], capture_output=True, text=True,
                       env=host_env())
    if r.returncode != 0:
        raise WallpaperError(r.stderr.strip() or f"gsettings set {schema} {key} failed")


def apply(path: str, lock_screen: bool = False, options: str = "zoom") -> None:
    uri = Path(path).resolve().as_uri()
    # GNOME 42+ keeps separate wallpapers for light and dark style; set both.
    _gsettings(BG, "picture-uri", uri)
    try:
        _gsettings(BG, "picture-uri-dark", uri)
    except WallpaperError:
        pass  # older GNOME without the dark key
    _gsettings(BG, "picture-options", options)
    if lock_screen:
        try:
            _gsettings(LOCK, "picture-uri", uri)
        except WallpaperError:
            pass  # removed in newer GNOME, where the lock screen follows the desktop
