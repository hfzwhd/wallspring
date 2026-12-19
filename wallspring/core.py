"""Fetch a new photo, save it, set it as wallpaper and record it."""

from __future__ import annotations

import datetime as dt
import fcntl
import os
import re
import time
from pathlib import Path

from . import config, history, net, thumbs, wallpaper
from .sources import Photo, SourceError, make

FALLBACK_SIZE = (3840, 2160)


class RefreshError(Exception):
    pass


def screen_size(cfg: dict) -> tuple[int, int]:
    w, h = int(cfg.get("width") or 0), int(cfg.get("height") or 0)
    return (w, h) if w > 0 and h > 0 else FALLBACK_SIZE


def next_change(cfg: dict) -> float | None:
    """When the next automatic change is due (epoch seconds), or None if off.

    "Every day" means once per calendar day: the first check after local midnight
    changes it, not 24 hours after the last change. "Every week" works the same
    way, seven days on. Hourly intervals count from the last change.
    """
    interval = cfg.get("interval", "daily")
    period = config.INTERVALS.get(interval, 0)
    if period == 0:
        return None
    last = float(cfg.get("last_change") or 0)
    if last <= 0:
        return 0.0
    if interval in ("daily", "weekly"):
        days = 1 if interval == "daily" else 7
        day = dt.datetime.fromtimestamp(last).date() + dt.timedelta(days=days)
        return dt.datetime.combine(day, dt.time()).timestamp()
    return last + period


def is_due(cfg: dict, now: float | None = None) -> bool:
    due = next_change(cfg)
    if due is None:
        return False
    now = time.time() if now is None else now
    return now >= due


def try_lock():
    """Take the wallpaper-change lock, so the app, the tray and the timer never change it at
    the same time. Returns an open file that holds the lock until closed, or None if busy."""
    path = config.data_dir() / "change.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    f = open(path, "w")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    return f


def _filename(photo: Photo) -> str:
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", photo.id)[:80]
    ext = ".png" if photo.image_url.lower().split("?")[0].endswith(".png") else ".jpg"
    return f"{photo.source}-{safe}{ext}"


def _prune(folder: Path, keep: int, protect: set[str]) -> None:
    if keep <= 0 or not folder.is_dir():
        return
    files = sorted((p for p in folder.iterdir() if p.is_file() and not p.name.startswith(".")),
                   key=lambda p: p.stat().st_mtime, reverse=True)
    for old in files[keep:]:
        if str(old) not in protect:
            try:
                old.unlink()
            except OSError:
                pass


def refresh(cfg: dict | None = None, secrets: dict | None = None) -> dict:
    """Get and set a new wallpaper from the configured source. Returns the history entry."""
    cfg = config.load() if cfg is None else cfg
    secrets = config.load_secrets() if secrets is None else secrets
    source = make(cfg.get("source", "bing"), cfg, secrets)
    w, h = screen_size(cfg)
    try:
        photo = source.fetch(w, h, history.seen_uids())
    except SourceError as e:
        raise RefreshError(str(e)) from e

    folder = Path(os.path.expanduser(cfg["download_dir"]))
    dest = folder / _filename(photo)
    try:
        if not dest.exists():
            net.download(photo.image_url, str(dest))
        wallpaper.apply(str(dest), cfg.get("set_lock_screen", False), cfg.get("picture_options", "zoom"))
    except (net.NetworkError, wallpaper.WallpaperError) as e:
        raise RefreshError(str(e)) from e

    source.on_used(photo)
    entry = history.add(photo, str(dest))
    _mark_changed()
    _prune(folder, int(cfg.get("keep_files") or 0), {e.get("path", "") for e in history.load()[:10]})
    update_thumbs()
    return entry


def apply_entry(entry: dict, cfg: dict | None = None) -> None:
    """Set a wallpaper from history again."""
    cfg = config.load() if cfg is None else cfg
    photo = Photo.from_dict(entry["photo"])
    path = entry.get("path") or str(Path(os.path.expanduser(cfg["download_dir"])) / _filename(photo))
    entry = dict(entry, path=path)
    if not Path(path).exists():
        try:
            net.download(photo.image_url, path)
        except net.NetworkError as e:
            raise RefreshError(f"The saved file is gone and could not be downloaded again: {e}") from e
    try:
        wallpaper.apply(path, cfg.get("set_lock_screen", False), cfg.get("picture_options", "zoom"))
    except wallpaper.WallpaperError as e:
        raise RefreshError(str(e)) from e
    history.touch(entry)
    _mark_changed()
    update_thumbs()


THUMB_COUNT = 12  # the app and the top-bar menu show the current wallpaper and earlier ones


def update_thumbs() -> None:
    """Make previews for the newest wallpapers and drop old ones."""
    recent = [e.get("path", "") for e in history.load()[:THUMB_COUNT] if e.get("path")]
    for path in recent:
        thumbs.ensure(path)
    thumbs.prune(set(recent))


def _mark_changed() -> None:
    # Re-read so a one-off override (like `next --source`) is not saved.
    saved = config.load()
    saved["last_change"] = int(time.time())
    config.save(saved)
