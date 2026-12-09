from .base import Photo, Source, SourceError
from .bing import BingSource
from .nasa import NasaSource
from .unsplash import UnsplashSource
from .wallhaven import WallhavenSource

SOURCES: dict[str, type[Source]] = {
    s.key: s for s in (BingSource, UnsplashSource, NasaSource, WallhavenSource)
}


def make(key: str, settings: dict, secrets: dict) -> Source:
    try:
        return SOURCES[key](settings, secrets)
    except KeyError:
        raise SourceError(f"Unknown source: {key}") from None


__all__ = ["Photo", "Source", "SourceError", "SOURCES", "make"]
