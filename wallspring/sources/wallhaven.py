"""Wallhaven. Safe-for-work only. No key needed."""

from __future__ import annotations

from .. import net
from .base import Photo, Source, SourceError

API = "https://wallhaven.cc/api/v1/search"


class WallhavenSource(Source):
    key = "wallhaven"
    name = "Wallhaven"
    description = "Community wallpapers, safe-for-work only. No key needed."

    def fetch(self, width, height, exclude):
        params = {
            "q": self.settings.get("wallhaven_query", "").strip(),
            "categories": self.settings.get("wallhaven_categories", "100"),  # general only
            "purity": "100",  # SFW only, always
            "sorting": "random",
            "atleast": f"{width}x{height}",
            "ratios": "landscape",
        }
        try:
            data = net.get_json(API, params)
        except net.NetworkError as e:
            raise SourceError(str(e)) from e
        items = data.get("data") or []
        if not items:
            raise SourceError("No Wallhaven wallpapers match this search.")
        pick = next((i for i in items if f"wallhaven-{i['id']}" not in exclude), items[0])
        tags = (self.settings.get("wallhaven_query") or "").strip()
        return Photo(
            source=self.key,
            id=pick["id"],
            image_url=pick["path"],
            page_url=pick.get("url", ""),
            title=tags.title() if tags else f"Wallhaven {pick['id']}",
            author="",
            extra={"resolution": pick.get("resolution", "")},
        )

