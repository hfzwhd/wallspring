"""Settings (JSON in ~/.config) and secrets (GNOME Keyring, with a file fallback)."""

from __future__ import annotations

import json
import os
from pathlib import Path

from . import APP_ID

INTERVALS = {  # seconds; 0 = only when asked
    "manual": 0,
    "hourly": 3600,
    "3hours": 3 * 3600,
    "daily": 86400,
    "weekly": 7 * 86400,
}

DEFAULTS = {
    "source": "bing",
    "interval": "daily",
    "download_dir": str(Path.home() / "Pictures" / "Wallspring"),
    "keep_files": 50,            # oldest downloads beyond this are deleted (0 = keep all)
    "set_lock_screen": False,
    "picture_options": "zoom",
    "width": 0,                  # 0 = detect from the monitor
    "height": 0,
    "unsplash_topic": "",
    "unsplash_topic_title": "",
    "unsplash_query": "",
    "unsplash_collections": "",
    "bing_market": "en-US",
    "nasa_mode": "random",
    "wallhaven_query": "nature",
    "wallhaven_categories": "100",
    "last_change": 0,
    "tray": True,                # stay in the top bar and start at login
    "panel_countdown": True,     # show the time left next to the top-bar icon
}

SECRET_KEYS = ("unsplash_key", "nasa_key")


def config_dir() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "wallspring"


def data_dir() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "wallspring"


def _config_file() -> Path:
    return config_dir() / "config.json"


def load() -> dict:
    cfg = dict(DEFAULTS)
    try:
        cfg.update(json.loads(_config_file().read_text()))
    except (FileNotFoundError, json.JSONDecodeError):
        pass
    return cfg


def save(cfg: dict) -> None:
    path = _config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({k: v for k, v in cfg.items() if k not in SECRET_KEYS}, indent=2))
    tmp.replace(path)


# ---- secrets -------------------------------------------------------------

def _secret_module():
    try:
        import gi
        gi.require_version("Secret", "1")
        from gi.repository import Secret
        schema = Secret.Schema.new(APP_ID, Secret.SchemaFlags.NONE,
                                   {"key": Secret.SchemaAttributeType.STRING})
        return Secret, schema
    except Exception:
        return None, None


def _secret_file() -> Path:
    return config_dir() / "secrets.json"


def _read_file_secrets() -> dict:
    try:
        return json.loads(_secret_file().read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def load_secrets() -> dict:
    Secret, schema = _secret_module()
    out = {}
    if Secret:
        for k in SECRET_KEYS:
            try:
                v = Secret.password_lookup_sync(schema, {"key": k}, None)
            except Exception:
                v = None
            if v:
                out[k] = v
    for k, v in _read_file_secrets().items():
        out.setdefault(k, v)
    return out


def save_secret(name: str, value: str) -> str:
    """Store a secret. Returns 'keyring' or 'file' to say where it went."""
    value = value.strip()
    Secret, schema = _secret_module()
    if Secret:
        try:
            if value:
                Secret.password_store_sync(schema, {"key": name}, Secret.COLLECTION_DEFAULT,
                                           f"Wallspring {name}", value, None)
            else:
                Secret.password_clear_sync(schema, {"key": name}, None)
            _write_file_secret(name, "")  # drop any old fallback copy
            return "keyring"
        except Exception:
            pass
    _write_file_secret(name, value)
    return "file"


def _write_file_secret(name: str, value: str) -> None:
    data = _read_file_secrets()
    if value:
        data[name] = value
    elif name in data:
        del data[name]
    else:
        return
    path = _secret_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(data, f)
