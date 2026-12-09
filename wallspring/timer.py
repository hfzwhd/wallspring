"""Turn the systemd user timer (which runs `wallspring-cli tick`) on or off."""

from __future__ import annotations

import shutil
import subprocess

from .hostenv import host_env

UNIT = "wallspring.timer"


def _systemctl(*args: str) -> bool:
    if not shutil.which("systemctl"):
        return False
    r = subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True,
                       env=host_env())
    return r.returncode == 0


def is_enabled() -> bool:
    return _systemctl("is-enabled", "--quiet", UNIT)


def set_enabled(on: bool) -> bool:
    """Returns True on success."""
    return _systemctl("enable", "--now", UNIT) if on else _systemctl("disable", "--now", UNIT)
