"""Command line: `wallspring-cli next`, `wallspring-cli tick` (used by the timer)."""

from __future__ import annotations

import argparse
import fcntl
import sys
import time

from . import __version__, config, core, history
from .sources import SOURCES


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="wallspring-cli", description="Fresh wallpapers for GNOME.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("next", help="set a new wallpaper now")
    n.add_argument("--source", choices=sorted(SOURCES), help="use this source once")
    sub.add_parser("tick", help="set a new wallpaper only if the interval has passed")
    sub.add_parser("current", help="show the current wallpaper and its credit")
    sub.add_parser("sources", help="list sources")
    sub.add_parser("setup", help="install and start the background timer, and report problems")
    sub.add_parser("status", help="show whether automatic changes are working")
    sub.add_parser("uninstall", help="remove the app-grid entry and background timer (AppImage)")
    a = sub.add_parser("apply", help="set an earlier wallpaper from the history again")
    a.add_argument("path", help="the photo file, as listed in the history")
    s = sub.add_parser("set", help="change a setting: source, interval or panel_countdown")
    s.add_argument("key", choices=sorted(SETTABLE))
    s.add_argument("value")
    sub.add_parser("thumbs", help="make missing previews for the top-bar menu")
    args = p.parse_args(argv)

    if args.cmd == "uninstall":
        from . import hostenv, integrate
        integrate.uninstall(hostenv.appimage_path())
        print("Removed the Wallspring app-grid entry and timer. Settings and photos were kept.")
        return 0
    cfg = config.load()
    if args.cmd == "set":
        return _set(cfg, args.key, args.value)
    if args.cmd == "thumbs":
        core.update_thumbs()
        return 0
    if args.cmd in ("setup", "status"):
        from . import hostenv, integrate, timer
        if args.cmd == "setup":
            appimage = hostenv.appimage_path()
            if appimage:
                integrate.install(appimage)
                print(f"Timer units point at {appimage}")
            else:
                integrate.install_extension(None)
            print(f"Top-bar extension: {integrate.extension_dir()}")
            ok, err = timer.ensure(cfg.get("interval", "daily"))
            if not ok:
                print(f"Could not start wallspring.timer: {err}", file=sys.stderr)
                return 1
        due = core.next_change(cfg)
        print(f"Interval: {cfg.get('interval')}")
        print(f"Timer enabled: {timer.is_enabled()}, running: {timer.is_active()}")
        if due is None:
            nxt = "off"
        elif due <= time.time():
            nxt = "due now (the timer checks every 15 minutes)"
        else:
            nxt = time.strftime("%Y-%m-%d %H:%M", time.localtime(due))
        print(f"Next change: {nxt}")
        return 0
    if args.cmd == "sources":
        for key, cls in SOURCES.items():
            mark = "*" if key == cfg["source"] else " "
            print(f"{mark} {key:10} {cls.description}")
        return 0
    if args.cmd == "current":
        e = history.current()
        if not e:
            print("No wallpaper set by Wallspring yet.")
            return 0
        ph = e["photo"]
        print(ph.get("title") or ph["id"])
        if ph.get("author"):
            print(f"by {ph['author']}" + (f" on {SOURCES[ph['source']].name}" if ph["source"] in SOURCES else ""))
        print(ph.get("page_url", ""))
        print(e["path"])
        return 0
    # Only one change at a time: the background timer and the top-bar menu can both ask.
    lock = _lock()
    if lock is None:
        print("Another wallpaper change is already running.")
        return 0
    if args.cmd == "apply":
        entry = next((e for e in history.load() if e.get("path") == args.path), None)
        if entry is None:
            print(f"wallspring: {args.path} is not in the history", file=sys.stderr)
            return 1
        try:
            core.apply_entry(entry, cfg)
        except core.RefreshError as err:
            print(f"wallspring: {err}", file=sys.stderr)
            return 1
        print(f"Set: {entry['photo'].get('title') or entry['photo'].get('id')}")
        return 0
    if args.cmd == "tick" and not core.is_due(cfg):
        due = core.next_change(cfg)
        if due is None:
            print("Automatic changes are off.")
        else:
            print("Not due yet. Next change after " + time.strftime("%Y-%m-%d %H:%M", time.localtime(due)))
        return 0
    if args.cmd == "next" and args.source:
        cfg = dict(cfg, source=args.source)
    try:
        e = core.refresh(cfg)
    except core.RefreshError as err:
        print(f"wallspring: {err}", file=sys.stderr)
        return 1
    ph = e["photo"]
    print(f"Set: {ph.get('title') or ph['id']}" + (f" by {ph['author']}" if ph.get("author") else ""))
    return 0


SETTABLE = {
    "source": sorted(SOURCES),
    "interval": list(config.INTERVALS),
    "panel_countdown": ["true", "false"],
}


def _set(cfg: dict, key: str, value: str) -> int:
    if value not in SETTABLE[key]:
        print(f"wallspring: {key} must be one of: {', '.join(SETTABLE[key])}", file=sys.stderr)
        return 2
    cfg[key] = value == "true" if key == "panel_countdown" else value
    config.save(cfg)
    if key == "interval":
        from . import timer
        ok, err = timer.ensure(value)
        if not ok:
            print(f"Could not update wallspring.timer: {err}", file=sys.stderr)
            return 1
    return 0


def _lock():
    path = config.data_dir() / "change.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    f = open(path, "w")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    return f  # held until the process exits


if __name__ == "__main__":
    sys.exit(main())
