import os
import stat
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from wallspring import config, core, history, net, wallpaper
from wallspring.sources import Photo


class TempHome(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {
            "XDG_CONFIG_HOME": f"{self.tmp.name}/config",
            "XDG_DATA_HOME": f"{self.tmp.name}/data"})
        self.env.start()
        self.nosecret = mock.patch.object(config, "_secret_module", return_value=(None, None))
        self.nosecret.start()

    def tearDown(self):
        self.nosecret.stop()
        self.env.stop()
        self.tmp.cleanup()


class ConfigTest(TempHome):
    def test_defaults_and_roundtrip(self):
        cfg = config.load()
        self.assertEqual(cfg["source"], "bing")
        cfg["source"] = "nasa"
        config.save(cfg)
        self.assertEqual(config.load()["source"], "nasa")

    def test_secret_file_fallback_is_private(self):
        self.assertEqual(config.save_secret("unsplash_key", " abc "), "file")
        self.assertEqual(config.load_secrets()["unsplash_key"], "abc")
        mode = stat.S_IMODE(os.stat(config._secret_file()).st_mode)
        self.assertEqual(mode, 0o600)
        config.save_secret("unsplash_key", "")
        self.assertNotIn("unsplash_key", config.load_secrets())

    def test_secrets_never_in_config(self):
        cfg = config.load()
        cfg["unsplash_key"] = "leak"
        config.save(cfg)
        self.assertNotIn("leak", Path(config._config_file()).read_text())


class DueTest(unittest.TestCase):
    def test_is_due(self):
        import datetime as dt
        evening = dt.datetime(2026, 12, 9, 22, 47).timestamp()
        before_midnight = dt.datetime(2026, 12, 9, 23, 59).timestamp()
        after_midnight = dt.datetime(2026, 12, 10, 0, 5).timestamp()
        self.assertFalse(core.is_due({"interval": "manual", "last_change": 0}, after_midnight))
        self.assertTrue(core.is_due({"interval": "daily", "last_change": 0}, evening))
        # Daily = new calendar day, not 24 hours later.
        self.assertFalse(core.is_due({"interval": "daily", "last_change": evening}, before_midnight))
        self.assertTrue(core.is_due({"interval": "daily", "last_change": evening}, after_midnight))
        self.assertFalse(core.is_due({"interval": "weekly", "last_change": evening}, after_midnight))
        self.assertTrue(core.is_due({"interval": "weekly", "last_change": evening},
                                    dt.datetime(2026, 12, 16, 0, 1).timestamp()))
        self.assertFalse(core.is_due({"interval": "hourly", "last_change": evening}, evening + 3000))
        self.assertTrue(core.is_due({"interval": "hourly", "last_change": evening}, evening + 3600))


class RefreshTest(TempHome):
    def test_refresh_downloads_sets_and_records(self):
        photo = Photo(source="bing", id="A_1", image_url="https://x/a.jpg", title="T")
        cfg = config.load()
        cfg["download_dir"] = f"{self.tmp.name}/pics"
        config.save(cfg)

        def fake_download(url, dest, headers=None):
            Path(dest).parent.mkdir(parents=True, exist_ok=True)
            Path(dest).write_bytes(b"img")
            return dest

        with mock.patch("wallspring.sources.bing.BingSource.fetch", return_value=photo), \
                mock.patch.object(net, "download", side_effect=fake_download), \
                mock.patch.object(wallpaper, "apply") as apply:
            entry = core.refresh(config.load(), {})
        self.assertTrue(entry["path"].endswith("pics/bing-A_1.jpg"))
        apply.assert_called_once()
        self.assertEqual(history.current()["photo"]["id"], "A_1")
        self.assertGreater(config.load()["last_change"], time.time() - 5)
        self.assertIn("bing-A_1", history.seen_uids())

    def test_one_off_source_not_saved(self):
        photo = Photo(source="nasa", id="2026-01-01", image_url="https://x/a.jpg")
        cfg = dict(config.load(), source="nasa", download_dir=f"{self.tmp.name}/p")
        with mock.patch("wallspring.sources.nasa.NasaSource.fetch", return_value=photo), \
                mock.patch.object(net, "download", side_effect=lambda u, d, h=None: Path(d).parent.mkdir(parents=True, exist_ok=True) or Path(d).write_bytes(b"x")), \
                mock.patch.object(wallpaper, "apply"):
            core.refresh(cfg, {})
        self.assertEqual(config.load()["source"], "bing")

    def test_prune_keeps_newest(self):
        folder = Path(self.tmp.name) / "f"
        folder.mkdir()
        for i in range(5):
            p = folder / f"{i}.jpg"
            p.write_bytes(b"x")
            os.utime(p, (i, i))
        core._prune(folder, 2, {str(folder / "0.jpg")})
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ["0.jpg", "3.jpg", "4.jpg"])


class WallpaperTest(unittest.TestCase):
    def test_sets_light_and_dark(self):
        calls = []
        with mock.patch.object(wallpaper, "_gsettings", side_effect=lambda *a: calls.append(a)):
            wallpaper.apply("/tmp/x.jpg")
        keys = [c[1] for c in calls]
        self.assertEqual(keys, ["picture-uri", "picture-uri-dark", "picture-options"])
        self.assertEqual(calls[0][2], "file:///tmp/x.jpg")


if __name__ == "__main__":
    unittest.main()
