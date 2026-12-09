"""History of wallpapers that were set ("look back" list)."""

from __future__ import annotations

import json
import time
from pathlib import Path

from .config import data_dir
from .sources import Photo

MAX_ENTRIES = 200


def _file() -> Path:
    return data_dir() / "history.json"


def load() -> list[dict]:
    try:
        return json.loads(_file().read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def add(photo: Photo, path: str) -> dict:
    entries = [e for e in load() if _uid(e) != photo.uid]
    entry = {"photo": photo.to_dict(), "path": path, "set_at": int(time.time())}
    entries.insert(0, entry)
    _save(entries[:MAX_ENTRIES])
    return entry


def _uid(entry: dict) -> str:
    p = entry.get("photo") or {}
    return f"{p.get('source', '')}-{p.get('id', '')}"


def current() -> dict | None:
    entries = load()
    return entries[0] if entries else None


def seen_uids() -> set[str]:
    return {_uid(e) for e in load()}


def touch(entry: dict) -> None:
    """Move an existing entry to the top (when re-applied from history)."""
    entries = [e for e in load() if e.get("path") != entry.get("path")]
    entry = dict(entry, set_at=int(time.time()))
    entries.insert(0, entry)
    _save(entries)


def _save(entries: list[dict]) -> None:
    f = _file()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(entries, indent=1))
    tmp.replace(f)
