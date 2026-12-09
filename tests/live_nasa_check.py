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

if "--dump" in sys.argv:
    import re
    from wallspring import net
    from wallspring.sources.nasa import SCIENCE_RANDOM, SCIENCE_TODAY
    for url in (SCIENCE_TODAY, SCIENCE_RANDOM):
        page = net.get_text(url)
        print("==", url, len(page))
        for m in re.finditer(r"assets\.science\.nasa\.gov/[^\"'\s<>]+apod[^\"'\s<>]*", page):
            ctx = page[max(0, m.start() - 160):m.start()].replace("\n", " ")
            print("IMG", m.start(), m.group(0)[:160], "|CTX|", ctx[-160:])
        for m in re.finditer(r"image-article/apod-[^\"'\s<>]+", page):
            print("ART", m.start(), m.group(0))
        for m in re.finditer(r"<h1[^>]*>(.*?)</h1>|og:title\" content=\"([^\"]+)", page, re.S):
            print("H1", m.start(), (m.group(1) or m.group(2) or "")[:120])
