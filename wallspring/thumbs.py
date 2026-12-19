"""Small preview images for the top-bar menu.

The GNOME Shell extension shows the current and recent wallpapers. Loading full-size
4K photos into GNOME Shell would waste a lot of memory, so Wallspring keeps a small
JPEG next to its history: <data dir>/thumbs/<photo file name without extension>.jpg
"""

from __future__ import annotations

from pathlib import Path

from .config import data_dir

WIDTH = 480


def thumbs_dir() -> Path:
    return data_dir() / "thumbs"


def thumb_path(image: str) -> Path:
    return thumbs_dir() / (Path(image).stem + ".jpg")


def ensure(image: str) -> Path | None:
    """Make the thumbnail for an image if it is missing. Returns its path, or None."""
    out = thumb_path(image)
    if out.exists():
        return out
    if not Path(image).exists():
        return None
    try:
        import gi
        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf
        pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(image, WIDTH, -1, True)
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(".tmp")
        try:
            pb.savev(str(tmp), "jpeg", ["quality"], ["85"])
        except Exception:  # no JPEG writer: PNG data works too, GNOME Shell reads either
            pb.savev(str(tmp), "png", [], [])
        tmp.replace(out)
        return out
    except Exception:
        return None


def prune(keep: set[str]) -> None:
    """Delete thumbnails whose photo is no longer in the history."""
    folder = thumbs_dir()
    if not folder.is_dir():
        return
    wanted = {thumb_path(p).name for p in keep}
    for f in folder.iterdir():
        if f.suffix == ".jpg" and f.name not in wanted:
            try:
                f.unlink()
            except OSError:
                pass
