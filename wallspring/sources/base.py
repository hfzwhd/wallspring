from __future__ import annotations

from dataclasses import asdict, dataclass, field


class SourceError(Exception):
    """A source could not provide a photo. The message is shown to the user."""


@dataclass
class Photo:
    source: str               # source key, e.g. "unsplash"
    id: str                   # id unique within the source
    image_url: str            # URL to download the full image from
    page_url: str = ""        # page about the photo, for "View online"
    title: str = ""
    author: str = ""
    author_url: str = ""
    location: str = ""
    # Unsplash requires a call to this URL when a photo is used as wallpaper.
    download_location: str = ""
    extra: dict = field(default_factory=dict)

    @property
    def uid(self) -> str:
        return f"{self.source}-{self.id}"

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Photo":
        known = {k: d[k] for k in cls.__dataclass_fields__ if k in d}
        return cls(**known)


class Source:
    key = ""
    name = ""
    needs_key = False
    description = ""

    def __init__(self, settings: dict, secrets: dict | None = None):
        self.settings = settings
        self.secrets = secrets or {}

    def is_ready(self) -> tuple[bool, str]:
        return True, ""

    def fetch(self, width: int, height: int, exclude: set[str]) -> Photo:
        """Return metadata for one new photo, avoiding uids in exclude where possible."""
        raise NotImplementedError

    def on_used(self, photo: Photo) -> None:
        """Called after a photo has been set as wallpaper."""
