"""Wallspring in the top bar: icon, live countdown and menu.

Runs inside the app (which stays running in the background while the top-bar icon is
on). It also changes the wallpaper right on time; the systemd timer is the backup for
when the app is not running.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path

import gi

gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf, Gio, GLib  # noqa: E402

from . import APP_NAME, config, core, history, thumbs, timer  # noqa: E402
from .sources import SOURCES  # noqa: E402
from .tray import MenuItem, Tray  # noqa: E402

INTERVALS = [
    ("manual", "Only when I ask"),
    ("hourly", "Every hour"),
    ("3hours", "Every 3 hours"),
    ("daily", "Every day"),
    ("weekly", "Every week"),
]
RECENT = 8               # earlier wallpapers in the menu
RETRY_SECONDS = 300      # wait before retrying an automatic change that failed
HOST_WAIT_SECONDS = 5    # how long to wait for the top bar to accept the icon


def format_left(seconds: float) -> str:
    """'4:05:09', or '3d 4:05:09' when a day or more is left."""
    t = max(0, int(seconds))
    d, h, m, s = t // 86400, t % 86400 // 3600, t % 3600 // 60, t % 60
    return f"{d}d {h}:{m:02}:{s:02}" if d else f"{h}:{m:02}:{s:02}"


def _icon_png(image: str, size: int = 48) -> bytes | None:
    thumb = thumbs.ensure(image)
    try:
        pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(thumb or image), size * 16 // 9, size, False)
        ok, data = pb.save_to_bufferv("png", [], [])
        return bytes(data) if ok else None
    except GLib.Error:
        return None


class TopBar:
    def __init__(self, app):
        self.app = app
        self.busy = False
        self.retry_at = 0.0
        self.checked = False          # waited long enough to know whether the top bar took the icon
        self.cfg = config.load()
        self.history: list[dict] = []
        self._icons: dict[str, bytes | None] = {}
        self._reload_id = 0
        self._monitors = []
        self._sources = []

        self.tray = Tray(APP_NAME, on_activate=app.show_window)
        self.tray.on_availability = lambda ok: self.app.on_tray_availability(ok)
        self.count_item = MenuItem("", on_click=app.show_window)
        self.next_item = MenuItem("Next Wallpaper", on_click=self.next_wallpaper,
                                  icon_name="view-refresh-symbolic")

        for folder, name in ((config.config_dir(), "config.json"), (config.data_dir(), "history.json")):
            self._watch(folder, name)
        self.tray.start()
        self.reload()
        self._sources.append(GLib.timeout_add_seconds(1, self._every_second))
        self._sources.append(GLib.timeout_add_seconds(HOST_WAIT_SECONDS, self._host_checked))

    @property
    def available(self) -> bool:
        return self.tray.available

    def stop(self) -> None:
        for sid in self._sources:
            GLib.source_remove(sid)
        self._sources = []
        for m in self._monitors:
            m.cancel()
        self._monitors = []
        self.tray.stop()

    def _host_checked(self):
        self.checked = True
        self.app.on_tray_availability(self.tray.available)
        return False

    # ---- state -------------------------------------------------------------
    def _watch(self, folder: Path, name: str) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        mon = Gio.File.new_for_path(str(folder)).monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, None)

        def changed(_m, f, other, _event):
            if (f and f.get_basename() == name) or (other and other.get_basename() == name):
                self._queue_reload()
        mon.connect("changed", changed)
        self._monitors.append(mon)

    def _queue_reload(self):
        if not self._reload_id:
            self._reload_id = GLib.timeout_add(250, self._reload_now)

    def _reload_now(self):
        self._reload_id = 0
        self.reload()
        self.app.refresh_windows()
        return False

    def reload(self) -> None:
        self.cfg = config.load()
        self.history = history.load()
        self.retry_at = 0.0
        self.build_menu()
        self.tick()

    def _icon(self, path: str) -> bytes | None:
        if path not in self._icons:
            self._icons[path] = _icon_png(path) if path and Path(path).exists() else None
        return self._icons[path]

    def build_menu(self) -> None:
        cfg = self.cfg
        items = [self.count_item]
        cur = self.history[0] if self.history else None
        if cur:
            ph = cur.get("photo") or {}
            src = SOURCES.get(ph.get("source", ""))
            credit = f"Photo by {ph['author']}" if ph.get("author") else (src.name if src else "")
            title = ph.get("title") or "Untitled"
            items.append(MenuItem(f"{title}  ·  {credit}" if credit else title,
                                  icon_data=self._icon(cur.get("path", "")), on_click=self.app.show_window))
        items += [MenuItem(separator=True), self.next_item]

        earlier = [e for e in self.history[1:] if e.get("path") and Path(e["path"]).exists()][:RECENT]
        if earlier:
            items.append(MenuItem("Earlier Wallpapers", children=[
                MenuItem((e.get("photo") or {}).get("title") or "Untitled", icon_data=self._icon(e["path"]),
                         on_click=lambda e=e: self.apply_entry(e))
                for e in earlier]))

        current_iv = cfg.get("interval", "daily")
        label = dict(INTERVALS).get(current_iv, "")
        items.append(MenuItem(f"Change Wallpaper: {label}", children=[
            MenuItem(text, toggle="radio", checked=key == current_iv,
                     on_click=lambda key=key: self.set_interval(key))
            for key, text in INTERVALS]))
        current_src = cfg.get("source", "bing")
        items.append(MenuItem(f"Source: {SOURCES[current_src].name if current_src in SOURCES else current_src}",
                              children=[MenuItem(cls.name, toggle="radio", checked=key == current_src,
                                                 on_click=lambda key=key: self.app.update_cfg(source=key))
                                        for key, cls in SOURCES.items()]))
        items.append(MenuItem("Show Countdown in Top Bar", toggle="checkmark",
                              checked=bool(cfg.get("panel_countdown", True)),
                              on_click=lambda: self.app.update_cfg(
                                  panel_countdown=not self.cfg.get("panel_countdown", True))))
        items += [
            MenuItem(separator=True),
            MenuItem("Open Wallspring", on_click=self.app.show_window),
            MenuItem("Preferences", on_click=self.app.show_preferences),
            MenuItem("Open Download Folder", on_click=lambda: self.app.on_open_folder()),
            MenuItem(separator=True),
            MenuItem("Quit Wallspring", on_click=self.app.quit),
        ]
        self.tray.set_menu(items)

    # ---- countdown ---------------------------------------------------------
    def _every_second(self):
        self.tick()
        return True

    def tick(self) -> None:
        now = time.time()
        due = core.next_change(self.cfg)
        off = due is None
        label = dict(INTERVALS).get(self.cfg.get("interval"), "").lower()

        if self.busy:
            short, line = "Changing…", "Changing the wallpaper…"
        elif off:
            short, line = "", "Automatic changes are off"
        elif due <= now:
            short, line = "Due now", "Next wallpaper is due now"
        else:
            short = format_left(due - now)
            at = time.strftime("%H:%M" if due - now < 86400 else "%a %H:%M", time.localtime(due))
            line = f"Next wallpaper in {short}  ·  {label}, at {at}"

        self.tray.set_label(short if self.cfg.get("panel_countdown", True) else "")
        self.tray.set_tooltip(line)
        if self.count_item.label != line:
            self.count_item.label = line
            self.tray.update_item(self.count_item)
        next_label = "Changing…" if self.busy else "Next Wallpaper"
        if self.next_item.label != next_label:
            self.next_item.label = next_label
            self.next_item.enabled = not self.busy
            self.tray.update_item(self.next_item)

        # Change it right on time; the background timer is the backup.
        if not off and due <= now and not self.busy and now >= self.retry_at:
            self.retry_at = now + RETRY_SECONDS
            self._change(lambda cfg: core.refresh(cfg), automatic=True)

    # ---- actions -----------------------------------------------------------
    def next_wallpaper(self) -> None:
        self._change(lambda cfg: core.refresh(cfg))

    def apply_entry(self, entry: dict) -> None:
        self._change(lambda cfg: core.apply_entry(entry, cfg))

    def set_interval(self, key: str) -> None:
        self.app.update_cfg(interval=key)
        timer.ensure(key)

    def _change(self, work, automatic: bool = False) -> None:
        if self.busy:
            return
        self.busy = True
        self.tick()
        cfg = dict(self.cfg)

        def run():
            lock = core.try_lock()
            if lock is None:
                return None  # the app window or the timer is changing it already
            try:
                work(cfg)
                return None
            except core.RefreshError as e:
                return str(e)
            except Exception as e:  # keep the top bar alive whatever happens
                return str(e)
            finally:
                lock.close()

        def done(err):
            self.busy = False
            self.reload()
            self.app.refresh_windows()
            if err and not automatic:
                self.app.notify_error(err)
            elif err:
                self.retry_at = time.time() + RETRY_SECONDS
            return False

        threading.Thread(target=lambda: GLib.idle_add(done, run()), daemon=True).start()
