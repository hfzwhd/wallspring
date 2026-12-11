"""Turn the systemd user timer (which runs `wallspring-cli tick`) on or off."""

from __future__ import annotations

import shutil
import subprocess

from .hostenv import host_env

UNIT = "wallspring.timer"


def _systemctl(*args: str) -> tuple[bool, str]:
    if not shutil.which("systemctl"):
        return False, "systemctl was not found"
    r = subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True,
                       env=host_env())
    return r.returncode == 0, (r.stderr or r.stdout).strip()


def is_enabled() -> bool:
    return _systemctl("is-enabled", "--quiet", UNIT)[0]


def is_active() -> bool:
    return _systemctl("is-active", "--quiet", UNIT)[0]


def set_enabled(on: bool) -> tuple[bool, str]:
    """Returns (ok, error message)."""
    if on:
        _systemctl("daemon-reload")
        return _systemctl("enable", "--now", UNIT)
    return _systemctl("disable", "--now", UNIT)


def ensure(interval: str) -> tuple[bool, str]:
    """Make the timer's state match the interval setting. Returns (ok, error message)."""
    want = interval != "manual"
    if want == (is_enabled() and is_active()):
        return True, ""
    return set_enabled(want)
