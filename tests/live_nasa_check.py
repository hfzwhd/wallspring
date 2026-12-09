"""Manual check of the NASA source tiers against the live sites (needs network)."""
import sys
sys.path.insert(0, ".")

from wallspring.sources import make
for mode in ("today", "random"):
    s = make("nasa", {"nasa_mode": mode}, {})
    for name in ("_from_api", "_from_science", "_from_site"):
        try:
            p = getattr(s, name)(mode, set()); print(mode, name, "OK", p.title, p.image_url)
        except Exception as e:
            print(mode, name, "ERR", e)
