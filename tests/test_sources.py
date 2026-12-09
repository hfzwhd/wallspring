import os
import tempfile
import unittest
from unittest import mock

from wallspring import net
from wallspring.sources import SourceError, make
from wallspring.sources.unsplash import utm

UNSPLASH_PHOTO = {
    "id": "abc123",
    "description": None,
    "alt_description": "green mountains under blue sky",
    "urls": {"raw": "https://images.unsplash.com/photo-1?ixid=xyz"},
    "links": {"html": "https://unsplash.com/photos/abc123",
              "download_location": "https://api.unsplash.com/photos/abc123/download?ixid=xyz"},
    "user": {"name": "Jane Doe", "links": {"html": "https://unsplash.com/@jane"}},
    "location": {"name": "Cameron Highlands, Malaysia"},
}

BING = {"images": [
    {"startdate": "20261209", "urlbase": "/th?id=OHR.MistyPeaks_EN-US123",
     "copyright": "Misty peaks, Alps (© John Smith/Getty Images)",
     "copyrightlink": "https://www.bing.com/search?q=alps", "title": "Above the clouds"},
    {"startdate": "20261208", "urlbase": "/th?id=OHR.OldTown_EN-US456",
     "copyright": "Old town (© A B)", "copyrightlink": "", "title": "Old town"},
]}


class UnsplashTest(unittest.TestCase):
    def test_needs_key(self):
        with self.assertRaises(SourceError):
            make("unsplash", {}, {}).fetch(1920, 1080, set())

    def test_fetch_maps_fields_and_credits(self):
        src = make("unsplash", {"unsplash_query": "forest"}, {"unsplash_key": "K"})
        with mock.patch.object(net, "get_json", return_value=[UNSPLASH_PHOTO]) as gj:
            p = src.fetch(2560, 1440, set())
        url, params, headers = gj.call_args.args
        self.assertTrue(url.endswith("/photos/random"))
        self.assertEqual(params["query"], "forest")
        self.assertEqual(headers["Authorization"], "Client-ID K")
        self.assertEqual(p.author, "Jane Doe")
        self.assertIn("utm_source=wallspring", p.author_url)
        self.assertIn("utm_medium=referral", p.page_url)
        self.assertTrue(p.image_url.startswith("https://images.unsplash.com/photo-1?ixid=xyz&w=2560"))
        self.assertEqual(p.location, "Cameron Highlands, Malaysia")
        self.assertEqual(p.title, "green mountains under blue sky")

    def test_collection_overrides_query(self):
        src = make("unsplash", {"unsplash_query": "x", "unsplash_collections": "1, 2"}, {"unsplash_key": "K"})
        with mock.patch.object(net, "get_json", return_value=[UNSPLASH_PHOTO]) as gj:
            src.fetch(100, 100, set())
        params = gj.call_args.args[1]
        self.assertEqual(params["collections"], "1,2")
        self.assertNotIn("query", params)

    def test_skips_seen(self):
        other = dict(UNSPLASH_PHOTO, id="zzz")
        src = make("unsplash", {}, {"unsplash_key": "K"})
        with mock.patch.object(net, "get_json", return_value=[UNSPLASH_PHOTO, other]):
            self.assertEqual(src.fetch(1, 1, {"unsplash-abc123"}).id, "zzz")

    def test_download_tracking_called(self):
        src = make("unsplash", {}, {"unsplash_key": "K"})
        with mock.patch.object(net, "get_json", return_value=[UNSPLASH_PHOTO]):
            p = src.fetch(1, 1, set())
        with mock.patch.object(net, "get_json", return_value={}) as gj:
            src.on_used(p)
        self.assertEqual(gj.call_args.args[0], UNSPLASH_PHOTO["links"]["download_location"])

    def test_bad_key_message(self):
        src = make("unsplash", {}, {"unsplash_key": "bad"})
        with mock.patch.object(net, "get_json", side_effect=net.NetworkError("api.unsplash.com answered 401: x")):
            with self.assertRaisesRegex(SourceError, "Access Key"):
                src.fetch(1, 1, set())

    def test_utm_keeps_existing_query(self):
        self.assertEqual(utm("https://x.com/a?b=1"), "https://x.com/a?b=1&utm_source=wallspring&utm_medium=referral")


class BingTest(unittest.TestCase):
    def test_today_first_and_parsing(self):
        with mock.patch.object(net, "get_json", return_value=BING):
            p = make("bing", {}, {}).fetch(1, 1, set())
        self.assertEqual(p.id, "MistyPeaks_EN-US123")
        self.assertEqual(p.image_url, "https://www.bing.com/th?id=OHR.MistyPeaks_EN-US123_UHD.jpg")
        self.assertEqual(p.author, "John Smith/Getty Images")
        self.assertEqual(p.title, "Above the clouds")
        self.assertEqual(p.location, "Misty peaks, Alps")

    def test_falls_back_to_older_when_seen(self):
        with mock.patch.object(net, "get_json", return_value=BING):
            p = make("bing", {}, {}).fetch(1, 1, {"bing-MistyPeaks_EN-US123"})
        self.assertEqual(p.id, "OldTown_EN-US456")


class NasaTest(unittest.TestCase):
    def test_skips_videos(self):
        data = [{"date": "2026-01-01", "media_type": "video", "url": "v"},
                {"date": "2026-01-02", "media_type": "image", "url": "u", "hdurl": "hd",
                 "title": "Nebula", "copyright": "\nSomeone\n"}]
        with mock.patch.object(net, "get_json", return_value=data) as gj:
            p = make("nasa", {}, {}).fetch(1, 1, set())
        self.assertEqual(gj.call_args.args[1]["api_key"], "DEMO_KEY")
        self.assertEqual(p.image_url, "hd")
        self.assertEqual(p.author, "Someone")
        self.assertEqual(p.page_url, "https://apod.nasa.gov/apod/ap260102.html")

    def test_only_video(self):
        with mock.patch.object(net, "get_json", return_value={"date": "2026-01-01", "media_type": "video"}), \
                mock.patch.object(net, "get_text", side_effect=net.NetworkError("offline")):
            with self.assertRaisesRegex(SourceError, "video"):
                make("nasa", {"nasa_mode": "today"}, {}).fetch(1, 1, set())


class WallhavenTest(unittest.TestCase):
    def test_sfw_and_size(self):
        data = {"data": [{"id": "x1", "path": "https://w.wallhaven.cc/full/x1.jpg",
                          "url": "https://wallhaven.cc/w/x1", "resolution": "3840x2160"}]}
        with mock.patch.object(net, "get_json", return_value=data) as gj:
            p = make("wallhaven", {"wallhaven_query": "lake"}, {}).fetch(2560, 1440, set())
        params = gj.call_args.args[1]
        self.assertEqual(params["purity"], "100")
        self.assertEqual(params["atleast"], "2560x1440")
        self.assertEqual(p.image_url, "https://w.wallhaven.cc/full/x1.jpg")


if __name__ == "__main__":
    unittest.main()
