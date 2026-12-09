"""Unsplash, using the user's own Access Key.

Follows https://help.unsplash.com/api-guidelines/unsplash-api-guidelines:
- image URLs come from photo.urls (hotlinked, resized with URL params)
- download_location is called when a photo is set as wallpaper
- the photographer and Unsplash are credited with utm links
"""

from __future__ import annotations

import urllib.parse

from .. import UTM_SOURCE, net
from .base import Photo, Source, SourceError

API = "https://api.unsplash.com"


def utm(url: str) -> str:
    if not url:
        return url
    parts = urllib.parse.urlsplit(url)
    q = urllib.parse.parse_qsl(parts.query)
    q += [("utm_source", UTM_SOURCE), ("utm_medium", "referral")]
    return urllib.parse.urlunsplit(parts._replace(query=urllib.parse.urlencode(q)))


def sized(raw_url: str, width: int, height: int) -> str:
    sep = "&" if "?" in raw_url else "?"
    params = {"w": str(width), "h": str(height), "fit": "crop", "crop": "entropy", "fm": "jpg", "q": "85"}
    return raw_url + sep + urllib.parse.urlencode(params)


class UnsplashSource(Source):
    key = "unsplash"
    name = "Unsplash"
    needs_key = True
    description = "Photos from Unsplash. Needs your own free Access Key."

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Client-ID {self.secrets.get('unsplash_key', '')}",
                "Accept-Version": "v1"}

    def is_ready(self):
        if not self.secrets.get("unsplash_key"):
            return False, "Add your Unsplash Access Key in Preferences to use Unsplash."
        return True, ""

    def topics(self) -> list[tuple[str, str]]:
        """Return (id, title) of Unsplash topics, for the theme picker."""
        data = net.get_json(f"{API}/topics", {"per_page": 30, "order_by": "featured"}, self._headers())
        return [(t["id"], t["title"]) for t in data]

    def fetch(self, width, height, exclude):
        ok, why = self.is_ready()
        if not ok:
            raise SourceError(why)
        params = {"orientation": "landscape", "content_filter": "high", "count": 5}
        query = self.settings.get("unsplash_query", "").strip()
        collections = self.settings.get("unsplash_collections", "").strip()
        topic = self.settings.get("unsplash_topic", "").strip()
        # The API ignores query when collections/topics are set, so pick one.
        if collections:
            params["collections"] = collections.replace(" ", "")
        elif topic:
            params["topics"] = topic
        elif query:
            params["query"] = query
        try:
            data = net.get_json(f"{API}/photos/random", params, self._headers())
        except net.NetworkError as e:
            msg = str(e)
            if " 401" in msg:
                raise SourceError("Unsplash rejected the Access Key. Check it in Preferences.") from e
            if " 403" in msg:
                raise SourceError("Unsplash hourly request limit reached. Try again later.") from e
            if " 404" in msg:
                raise SourceError("No Unsplash photos match this theme or collection.") from e
            raise SourceError(msg) from e
        if isinstance(data, dict):
            data = [data]
        if not data:
            raise SourceError("Unsplash returned no photos.")
        pick = next((p for p in data if f"unsplash-{p['id']}" not in exclude), data[0])
        return self._to_photo(pick, width, height)

    def _to_photo(self, p: dict, width: int, height: int) -> Photo:
        user = p.get("user") or {}
        loc = (p.get("location") or {}).get("name") or ""
        return Photo(
            source=self.key,
            id=p["id"],
            image_url=sized(p["urls"]["raw"], width, height),
            page_url=utm(p.get("links", {}).get("html", "")),
            title=p.get("description") or p.get("alt_description") or "",
            author=user.get("name", ""),
            author_url=utm(user.get("links", {}).get("html", "")),
            location=loc,
            download_location=p.get("links", {}).get("download_location", ""),
        )

    def on_used(self, photo):
        if photo.download_location and self.secrets.get("unsplash_key"):
            try:
                net.get_json(photo.download_location, None, self._headers())
            except net.NetworkError:
                pass  # tracking failure must not break the wallpaper change
