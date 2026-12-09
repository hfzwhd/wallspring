"""Environment for commands run on the host.

Inside the AppImage, AppRun points LD_LIBRARY_PATH and friends at the bundled
libraries. Host programs such as gsettings and systemctl must not inherit that,
so this restores the caller's original values.
"""

from __future__ import annotations

import os


def host_env() -> dict[str, str]:
    env = dict(os.environ)
    for var in env.pop("WALLSPRING_BUNDLE_VARS", "").split():
        orig = env.pop(f"WALLSPRING_ORIG_{var}", None)
        if orig is None:
            env.pop(var, None)
        else:
            env[var] = orig
    return env


def appimage_path() -> str | None:
    """Path of the running AppImage file, if we are running from one."""
    return os.environ.get("APPIMAGE") or None
