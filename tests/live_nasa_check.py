"""Manual check of the NASA source tiers against the live sites (needs network)."""
import sys
sys.path.insert(0, ".")

from wallspring.sources import make
for mode in ("today", "random"):
    s = make("nasa", {"nasa_mode": mode}, {})
    for name in ("_from_api", "_from_science", "_from_site"):
        try:
            p = getattr(s, name)(mode, set()); print(mode, name, "OK", p.id, p.title, p.image_url)
            import urllib.request
            req = urllib.request.Request(p.image_url, method="HEAD", headers={"User-Agent": "Wallspring"})
            with urllib.request.urlopen(req, timeout=30) as r:
                print("   image:", r.status, r.headers.get("Content-Type"), r.headers.get("Content-Length"))
        except Exception as e:
            print(mode, name, "ERR", e)

