"""NASA Astronomy Picture of the Day. Works with NASA's shared DEMO_KEY."""

from __future__ import annotations

from .. import net
from .base import Photo, Source, SourceError

API = "https://api.nasa.gov/planetary/apod"


class NasaSource(Source):
    key = "nasa"
    name = "NASA picture of the day"
    description = "Space photos from NASA APOD. An optional free key raises the limit."

    def fetch(self, width, height, exclude):
        api_key = self.secrets.get("nasa_key") or "DEMO_KEY"
        mode = self.settings.get("nasa_mode", "random")
        params = {"api_key": api_key, "thumbs": "false"}
        if mode == "random":
            params["count"] = 10
        try:
            data = net.get_json(API, params)
        except net.NetworkError as e:
            if " 429" in str(e):
                raise SourceError("NASA's request limit was reached. Add your own free key in Preferences.") from e
            raise SourceError(str(e)) from e
        items = data if isinstance(data, list) else [data]
        images = [i for i in items if i.get("media_type") == "image" and (i.get("hdurl") or i.get("url"))]
        if not images:
            raise SourceError("Today's NASA picture is a video. Try random mode or another source.")
        pick = next((i for i in images if f"nasa-{i['date']}" not in exclude), images[0])
        return Photo(
            source=self.key,
            id=pick["date"],
            image_url=pick.get("hdurl") or pick["url"],
            page_url=f"https://apod.nasa.gov/apod/ap{pick['date'][2:].replace('-', '')}.html",
            title=pick.get("title", ""),
            author=(pick.get("copyright") or "NASA").strip().replace("\n", " "),
        )
