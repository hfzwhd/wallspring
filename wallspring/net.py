"""Small HTTP helpers built on urllib so the core has no third-party deps."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import urllib.error
import urllib.parse
import urllib.request

from . import __version__

USER_AGENT = f"Wallspring/{__version__} (+https://github.com/hfzwhd/wallspring)"
TIMEOUT = 30


class NetworkError(Exception):
    """Raised when a request fails, with a message fit to show the user."""


def _request(url: str, headers: dict[str, str] | None = None) -> urllib.request.Request:
    h = {"User-Agent": USER_AGENT}
    if headers:
        h.update(headers)
    return urllib.request.Request(url, headers=h)


def get_json(url: str, params: dict | None = None, headers: dict[str, str] | None = None):
    if params:
        clean = {k: v for k, v in params.items() if v not in (None, "")}
        sep = "&" if "?" in url else "?"
        url = url + sep + urllib.parse.urlencode(clean)
    try:
        with urllib.request.urlopen(_request(url, headers), timeout=TIMEOUT) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", "replace")[:300]
        except Exception:
            pass
        raise NetworkError(f"{urllib.parse.urlsplit(url).netloc} answered {e.code}: {body or e.reason}") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise NetworkError(f"Could not reach {urllib.parse.urlsplit(url).netloc}: {e}") from e


def get_text(url: str, headers: dict[str, str] | None = None) -> str:
    try:
        with urllib.request.urlopen(_request(url, headers), timeout=TIMEOUT) as resp:
            charset = resp.headers.get_content_charset() or "utf-8"
            return resp.read().decode(charset, "replace")
    except urllib.error.HTTPError as e:
        raise NetworkError(f"{urllib.parse.urlsplit(url).netloc} answered {e.code}") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise NetworkError(f"Could not reach {urllib.parse.urlsplit(url).netloc}: {e}") from e


def download(url: str, dest: str, headers: dict[str, str] | None = None) -> str:
    """Download url to dest atomically. Returns dest."""
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(dest), prefix=".part-")
    try:
        with urllib.request.urlopen(_request(url, headers), timeout=TIMEOUT * 4) as resp, \
                os.fdopen(fd, "wb") as out:
            shutil.copyfileobj(resp, out)
        os.replace(tmp, dest)
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise NetworkError(f"Download failed: {e}") from e
    return dest
