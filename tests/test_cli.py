import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

from wallspring import cli, config, core, history
from wallspring.sources import Photo


class CliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": f"{self.tmp.name}/c",
                                                "XDG_DATA_HOME": f"{self.tmp.name}/d"})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_set_source_and_countdown(self):
        self.assertEqual(self.run_cli("set", "source", "nasa")[0], 0)
        self.assertEqual(self.run_cli("set", "panel_countdown", "false")[0], 0)
        cfg = config.load()
        self.assertEqual(cfg["source"], "nasa")
        self.assertIs(cfg["panel_countdown"], False)

    def test_set_interval_updates_timer(self):
        with mock.patch("wallspring.timer.ensure", return_value=(True, "")) as ensure:
            self.assertEqual(self.run_cli("set", "interval", "hourly")[0], 0)
        ensure.assert_called_once_with("hourly")
        self.assertEqual(config.load()["interval"], "hourly")

    def test_set_rejects_bad_value(self):
        code, _, err = self.run_cli("set", "interval", "fortnightly")
        self.assertEqual(code, 2)
        self.assertIn("must be one of", err)

    def test_apply_from_history(self):
        photo = Photo(source="bing", id="abc", image_url="https://x/abc.jpg", title="Hills")
        path = f"{self.tmp.name}/bing-abc.jpg"
        open(path, "wb").close()
        history.add(photo, path)
        with mock.patch("wallspring.core.apply_entry") as apply_entry:
            code, out, _ = self.run_cli("apply", path)
        self.assertEqual(code, 0)
        self.assertEqual(apply_entry.call_args[0][0]["path"], path)
        self.assertIn("Hills", out)
        self.assertEqual(self.run_cli("apply", "/nope.jpg")[0], 1)

    def test_one_change_at_a_time(self):
        held = core.try_lock()
        try:
            with mock.patch("wallspring.core.refresh") as refresh:
                code, out, _ = self.run_cli("next")
            self.assertEqual(code, 0)
            self.assertIn("already", out)
            refresh.assert_not_called()
        finally:
            held.close()


if __name__ == "__main__":
    unittest.main()
