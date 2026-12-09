"""Temporary: dump APOD page structure."""
import re, sys
sys.path.insert(0, ".")
from wallspring import net
page = net.get_text("https://science.nasa.gov/apod/")
for m in re.finditer(r"image-article/apod-[^\"'\s<>]+", page):
    seg = page[m.start():m.start() + 3000]
    imgs = re.findall(r"(?:src|srcset|href)=\"([^\"]+)\"", seg)[:6]
    print("ART", m.start(), m.group(0), "->", imgs)
art = re.findall(r"https://science\.nasa\.gov/image-article/apod-2026-december-[^\"'\s<>]+", page)
print("DEC", art[:3])
if art:
    a = net.get_text(art[0])
    body = a[a.find("</head>"):]
    for m in re.finditer(r"assets\.science\.nasa\.gov/[^\"'\s<>]+", a):
        print("AIMG", m.start(), "head" if m.start() < a.find("</head>") else "body", m.group(0)[:150])
