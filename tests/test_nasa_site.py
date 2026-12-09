import unittest
from unittest import mock

from wallspring import net
from wallspring.sources import make
from wallspring.sources.nasa import parse_page, parse_science_page

PAGE = """<html><head><title> APOD: 2026 December 9 - The Horsehead &amp; Flame
</title></head><body><center>
<p><a href="image/2612/horsehead_big.jpg"><IMG SRC="image/2612/horsehead_1024.jpg"></a>
</center><center><b> The Horsehead &amp; Flame </b> <br>
<b> Image Credit &amp; <a href="lib/about_apod.html#srapply">Copyright</a>: </b>
<a href="https://example.com">Jane Astro</a>
</center></body></html>"""

SCIENCE = """<html><a href="https://science.nasa.gov/image-article/apod-2018-december-1-mount-everest-star-trails/">x</a>
<img src="https://assets.science.nasa.gov/dynamicimage/assets/science/cds/apod/apod/2018/december/EverestStarTrailsJeffDai.jpg?w=2000&h=1333&fit=clip">
<a href="https://science.nasa.gov/image-article/apod-2026-june-3-other/">nav</a></html>"""

VIDEO = "<html><title>APOD: x - Video</title><iframe src='https://youtube.com/x'></iframe></html>"


class NasaSiteTest(unittest.TestCase):
    def test_parse(self):
        p = parse_page(PAGE, "2026-12-09")
        self.assertEqual(p.image_url, "https://apod.nasa.gov/apod/image/2612/horsehead_big.jpg")
        self.assertEqual(p.title, "The Horsehead & Flame")
        self.assertEqual(p.author, "Jane Astro")
        self.assertEqual(p.page_url, "https://apod.nasa.gov/apod/ap261209.html")

    def test_parse_science(self):
        p = parse_science_page(SCIENCE)
        self.assertEqual(p.image_url, "https://assets.science.nasa.gov/dynamicimage/assets/science/cds/apod/"
                                      "apod/2018/december/EverestStarTrailsJeffDai.jpg")
        self.assertEqual(p.id, "2018-12-01")
        self.assertEqual(p.title, "Mount everest star trails")
        self.assertIn("apod-2018-december-1", p.page_url)

    def test_video_page(self):
        self.assertIsNone(parse_page(VIDEO, "2026-12-09"))

    def test_falls_back_to_site_when_api_down(self):
        down = net.NetworkError("api.nasa.gov answered 503: upstream connect error")
        with mock.patch.object(net, "get_json", side_effect=down), \
                mock.patch.object(net, "get_text", side_effect=[net.NetworkError("x"), VIDEO, PAGE]):
            p = make("nasa", {"nasa_mode": "random"}, {}).fetch(1, 1, set())
        self.assertTrue(p.image_url.endswith("horsehead_big.jpg"))

    def test_science_used_when_api_down(self):
        down = net.NetworkError("api.nasa.gov answered 503")
        with mock.patch.object(net, "get_json", side_effect=down), \
                mock.patch.object(net, "get_text", return_value=SCIENCE):
            p = make("nasa", {"nasa_mode": "today"}, {}).fetch(1, 1, set())
        self.assertIn("EverestStarTrails", p.image_url)

    def test_friendly_error_when_both_down(self):
        down = net.NetworkError("api.nasa.gov answered 503: upstream connect error")
        with mock.patch.object(net, "get_json", side_effect=down), \
                mock.patch.object(net, "get_text", side_effect=net.NetworkError("x")):
            with self.assertRaisesRegex(Exception, "not responding"):
                make("nasa", {}, {}).fetch(1, 1, set())


if __name__ == "__main__":
    unittest.main()
