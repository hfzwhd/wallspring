"""NASA Astronomy Picture of the Day.

Tries, in order:
1. the APOD API at api.nasa.gov (works with NASA's shared DEMO_KEY),
2. APOD's new home on science.nasa.gov (since 2026),
3. the classic apod.nasa.gov archive pages.
The API has been unreliable since APOD moved, so the fallbacks matter.
"""

from __future__ import annotations

import datetime as dt
import html
import random
import re

from .. import net
from .base import Photo, Source, SourceError

API = "https://api.nasa.gov/planetary/apod"
SITE = "https://apod.nasa.gov/apod/"
SCIENCE_TODAY = "https://science.nasa.gov/apod/"
SCIENCE_RANDOM = "https://science.nasa.gov/apod/random-apod/"
MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august",
          "september", "october", "november", "december"]
SCIENCE_IMG = re.compile(
    r"https://assets\.science\.nasa\.gov/dynamicimage/assets/science/cds/apod/apod/"
    r"(\d{4})/([a-z]+)/([^\"'?\s<>]+\.(?:jpe?g|png))", re.I)
SCIENCE_ARTICLE = re.compile(
    r"https://science\.nasa\.gov/image-article/apod-(\d{4})-([a-z]+)-(\d{1,2})-([a-z0-9-]+)/", re.I)
FIRST_DAY = dt.date(1995, 6, 20)


def page_url(date: str) -> str:
    return f"{SITE}ap{date[2:].replace('-', '')}.html"


def parse_page(page: str, date: str) -> Photo | None:
    """Read an apYYMMDD.html page. Returns None when that day is not a picture."""
    m = re.search(r'<a\s+href="(image/[^"]+\.(?:jpe?g|png|gif))"', page, re.I)
    if not m:
        return None
    title = ""
    t = re.search(r"<title>(.*?)</title>", page, re.I | re.S)
    if t:
        title = html.unescape(t.group(1)).split(" - ", 1)[-1].strip()
    author = "NASA"
    c = re.search(r"Credit(.*?)</center>", page, re.I | re.S)
    if c:
        text = html.unescape(re.sub(r"<[^>]+>", " ", c.group(1)))
        text = re.sub(r"^[^:]*:\s*", "", " ".join(text.split()))
        if text:
            author = text[:120]
    return Photo(source="nasa", id=date, image_url=SITE + m.group(1), page_url=page_url(date),
                 title=title, author=author)


def _science_date(year: str, month: str, day: str) -> str:
    m = MONTHS.index(month.lower()) + 1 if month.lower() in MONTHS else 0
    return f"{year}-{m:02d}-{int(day):02d}" if m else ""


def science_entries(page: str) -> list[Photo]:
    """APOD pictures linked from a science.nasa.gov page, in page order.

    Each picture is an image-article link followed by its <img>. The page's <head>
    always shows the same site-wide image, so it is skipped. Videos have no
    still image and are left out.
    """
    body_start = page.find("</head>")
    body = page[body_start:] if body_start >= 0 else page
    arts = list(SCIENCE_ARTICLE.finditer(body))
    out, seen = [], set()
    for i, art in enumerate(arts):
        stop = arts[i + 1].start() if i + 1 < len(arts) else len(body)
        img = SCIENCE_IMG.search(body, art.end(), min(stop, art.end() + 2000))
        if not img:
            continue
        date = _science_date(art.group(1), art.group(2), art.group(3))
        if not date or date in seen:
            continue
        seen.add(date)
        out.append(Photo(source="nasa", id=date, image_url=img.group(0), page_url=art.group(0),
                         title=art.group(4).replace("-", " ").strip().capitalize(), author="NASA APOD"))
    return out


def parse_science_page(page: str, newest: bool = False) -> Photo | None:
    """The page's main picture: the first one, or with newest=True the most recent."""
    entries = science_entries(page)
    if not entries:
        return None
    return max(entries, key=lambda p: p.id) if newest else entries[0]


def article_links(page: str) -> list[tuple[str, str, str]]:
    """(date, url, title) of APOD article links on a page, newest first."""
    out = {}
    for art in SCIENCE_ARTICLE.finditer(page):
        date = _science_date(art.group(1), art.group(2), art.group(3))
        if date:
            out.setdefault(date, (date, art.group(0), art.group(4).replace("-", " ").strip().capitalize()))
    return sorted(out.values(), reverse=True)


def parse_article(page: str, date: str, url: str, title: str) -> Photo | None:
    """Read an image-article page. Its og:image is the APOD picture itself."""
    head = page[:page.find("</head>")] if "</head>" in page else page
    year, month = date[:4], MONTHS[int(date[5:7]) - 1]
    for img in SCIENCE_IMG.finditer(head):
        # A video APOD falls back to a site-wide image from another month; skip it.
        if img.group(1) == year and img.group(2).lower() == month:
            t = re.search(r'<meta property="og:title" content="([^"]+)"', head)
            if t:
                clean = html.unescape(t.group(1)).replace(" - NASA Science", "")
                clean = re.sub(r"^APOD:\s*\d{4}\s+\w+\s+\d{1,2}\s*-\s*", "", clean).strip()
                title = clean or title
            return Photo(source="nasa", id=date, image_url=img.group(0), page_url=url, title=title,
                         author="NASA APOD")
    return None


class NasaSource(Source):
    key = "nasa"
    name = "NASA picture of the day"
    description = "Space photos from NASA APOD. An optional free key raises the limit."

    def fetch(self, width, height, exclude):
        mode = self.settings.get("nasa_mode", "random")
        errors = []
        for attempt in (self._from_api, self._from_science, self._from_site):
            try:
                return attempt(mode, exclude)
            except SourceError as e:
                errors.append(e)
        # Prefer a specific message (rate limit, video) over the generic one.
        raise next((e for e in errors if "not responding" not in str(e)), errors[0])

    # ---- science.nasa.gov ------------------------------------------------
    def _from_science(self, mode, exclude) -> Photo:
        if mode != "random":
            return self._science_latest(exclude)
        found = None
        for _ in range(3):
            try:
                photo = parse_science_page(net.get_text(SCIENCE_RANDOM))
            except net.NetworkError:
                break
            if photo and photo.uid not in exclude:
                return photo
            found = found or photo
        if found:
            return found
        raise SourceError("NASA's picture site is not responding right now. Try again later.")

    def _science_latest(self, exclude) -> Photo:
        """Today's picture, or the most recent one when today's is a video."""
        try:
            links = article_links(net.get_text(SCIENCE_TODAY))
        except net.NetworkError as e:
            raise SourceError("NASA's picture site is not responding right now. Try again later.") from e
        for date, url, title in links[:3]:
            try:
                photo = parse_article(net.get_text(url), date, url, title)
            except net.NetworkError:
                continue
            if photo:
                return photo
        raise SourceError("NASA's picture site is not responding right now. Try again later.")

    # ---- APOD API -------------------------------------------------------
    def _from_api(self, mode, exclude) -> Photo:
        api_key = self.secrets.get("nasa_key") or "DEMO_KEY"
        params = {"api_key": api_key, "thumbs": "false"}
        if mode == "random":
            params["count"] = 10
        try:
            data = net.get_json(API, params)
        except net.NetworkError as e:
            if " 429" in str(e):
                raise SourceError("NASA's request limit was reached. Add your own free key in Preferences.") from e
            raise SourceError("NASA's picture service is not responding right now. Try again later.") from e
        items = data if isinstance(data, list) else [data]
        images = [i for i in items if i.get("media_type") == "image" and (i.get("hdurl") or i.get("url"))]
        if not images:
            raise SourceError("Today's NASA picture is a video. Try random mode or another source.")
        pick = next((i for i in images if f"nasa-{i['date']}" not in exclude), images[0])
        return Photo(
            source=self.key,
            id=pick["date"],
            image_url=pick.get("hdurl") or pick["url"],
            page_url=page_url(pick["date"]),
            title=pick.get("title", ""),
            author=(pick.get("copyright") or "NASA").strip().replace("\n", " "),
        )

    # ---- apod.nasa.gov pages -------------------------------------------------
    def _from_site(self, mode, exclude) -> Photo:
        today = dt.date.today()
        if mode == "random":
            span = (today - FIRST_DAY).days
            days = [FIRST_DAY + dt.timedelta(days=random.randint(0, span)) for _ in range(6)]
        else:
            days = [today, today - dt.timedelta(days=1)]  # today's page may not be up yet
        found = None
        for day in days:
            date = day.isoformat()
            try:
                photo = parse_page(net.get_text(page_url(date)), date)
            except net.NetworkError:
                continue
            if photo:
                if photo.uid not in exclude:
                    return photo
                found = found or photo
        if found:
            return found
        raise SourceError("NASA's picture site is not responding right now. Try again later.")
