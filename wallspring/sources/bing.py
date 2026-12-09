"""Bing's daily homepage image. No key needed; one new photo per day."""

from __future__ import annotations

import random
import re

from .. import net
from .base import Photo, Source, SourceError

ARCHIVE = "https://www.bing.com/HPImageArchive.aspx"


class BingSource(Source):
    key = "bing"
    name = "Bing photo of the day"
    description = "Bing's daily photo, plus the last week. No key needed."

    def fetch(self, width, height, exclude):
        market = self.settings.get("bing_market", "en-US") or "en-US"
        try:
            data = net.get_json(ARCHIVE, {"format": "js", "idx": 0, "n": 8, "mkt": market})
        except net.NetworkError as e:
            raise SourceError(str(e)) from e
        images = data.get("images") or []
        if not images:
            raise SourceError("Bing returned no images.")
        fresh = [i for i in images if f"bing-{self._id(i)}" not in exclude]
        # Prefer today's image; otherwise a random recent one.
        img = fresh[0] if fresh and fresh[0] is images[0] else random.choice(fresh or images)
        return self._to_photo(img)

    @staticmethod
    def _id(img: dict) -> str:
        m = re.search(r"OHR\.([^_]+_[^_]+)", img.get("urlbase", ""))
        return m.group(1) if m else img.get("startdate", "") or img.get("hsh", "")

    def _to_photo(self, img: dict) -> Photo:
        copyright_ = img.get("copyright", "")
        title, author = img.get("title", ""), ""
        m = re.match(r"(.*?)\s*\((?:©|©)\s*(.+)\)\s*$", copyright_)
        if m:
            title = title or m.group(1)
            author = m.group(2)
        location = m.group(1) if m else ""
        return Photo(
            source=self.key,
            id=self._id(img),
            image_url="https://www.bing.com" + img["urlbase"] + "_UHD.jpg",
            page_url=img.get("copyrightlink", ""),
            title=title,
            author=author,
            location=location if location != title else "",
        )
