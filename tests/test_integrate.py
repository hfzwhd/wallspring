import os
import tempfile
import unittest
from unittest import mock

from wallspring import hostenv, integrate


class HostEnvTest(unittest.TestCase):
    def test_restores_original_and_drops_bundled(self):
        env = {"WALLSPRING_BUNDLE_VARS": "LD_LIBRARY_PATH PYTHONHOME XDG_DATA_DIRS",
               "LD_LIBRARY_PATH": "/app/lib", "PYTHONHOME": "/app/usr",
               "XDG_DATA_DIRS": "/app/share:/usr/share", "WALLSPRING_ORIG_XDG_DATA_DIRS": "/usr/share",
               "HOME": "/home/x"}
        with mock.patch.dict(os.environ, env, clear=True):
            out = hostenv.host_env()
        self.assertNotIn("LD_LIBRARY_PATH", out)
        self.assertNotIn("PYTHONHOME", out)
        self.assertEqual(out["XDG_DATA_DIRS"], "/usr/share")
        self.assertEqual(out["HOME"], "/home/x")
        self.assertFalse(any(k.startswith("WALLSPRING_") for k in out))


class IntegrateTest(unittest.TestCase):
    def test_install_writes_units_pointing_at_appimage(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict(os.environ, {"XDG_DATA_HOME": f"{tmp}/d", "XDG_CONFIG_HOME": f"{tmp}/c",
                                             "APPDIR": tmp}), \
                mock.patch.object(integrate, "_run") as run:
            with open(f"{tmp}/io.github.hfzwhd.Wallspring.svg", "w") as f:
                f.write("<svg/>")
            app = "/home/x/Apps/Wall spring.AppImage"
            self.assertTrue(integrate.install(app))
            p = integrate.paths()
            self.assertIn('ExecStart="/home/x/Apps/Wall spring.AppImage" --cli tick', p["service"].read_text())
            self.assertIn('Exec="/home/x/Apps/Wall spring.AppImage"\n', p["desktop"].read_text())
            self.assertTrue(p["timer"].exists())
            run.assert_any_call("systemctl", "--user", "daemon-reload")
            run.assert_any_call("gio", "set", "-t", "string", app, "metadata::custom-icon",
                                p["icon"].as_uri())
            self.assertFalse(integrate.install(app))  # nothing changed the second time
            integrate.uninstall()
            self.assertFalse(p["service"].exists())
            self.assertFalse(p["desktop"].exists())

    def test_installs_top_bar_extension_and_turns_it_on_once(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict(os.environ, {"XDG_DATA_HOME": f"{tmp}/d", "XDG_CONFIG_HOME": f"{tmp}/c"}), \
                mock.patch.object(integrate, "_run"), \
                mock.patch.object(integrate, "enable_extension") as enable, \
                mock.patch.object(integrate, "_gsettings_list", return_value=None):
            app = "/home/x/Wallspring.AppImage"
            integrate.install(app)
            ext = integrate.extension_dir()
            self.assertTrue((ext / "metadata.json").exists())
            self.assertTrue((ext / "extension.js").exists())
            self.assertTrue((ext / "icons" / "wallspring-symbolic.svg").exists())
            cli = integrate.paths()["cli"]
            self.assertIn("exec '/home/x/Wallspring.AppImage' --cli \"$@\"", cli.read_text())
            self.assertTrue(os.access(cli, os.X_OK))
            self.assertIn("Exec=\"/home/x/Wallspring.AppImage\" --preferences",
                          integrate.paths()["desktop"].read_text())
            integrate.install(app)
            enable.assert_called_once()  # a user who turns it off keeps it off
            integrate.uninstall(app)
            self.assertFalse(ext.exists())
            self.assertFalse(cli.exists())


if __name__ == "__main__":
    unittest.main()
