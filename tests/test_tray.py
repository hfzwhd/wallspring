import os
import tempfile
import unittest
from unittest import mock

try:
    import gi  # noqa: F401
    from gi.repository import GLib
    from wallspring.tray import MenuItem, Tray
except Exception:  # PyGObject is not installed (e.g. CI's plain Python)
    Tray = None


@unittest.skipIf(Tray is None, "needs PyGObject")
class TrayMenuTest(unittest.TestCase):
    def test_layout_and_click(self):
        clicked = []
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"XDG_DATA_HOME": tmp}):
            tray = Tray("Wallspring", on_activate=lambda: None)
            self.assertTrue(os.path.exists(f"{tmp}/wallspring/icons/wallspring-tray-symbolic.svg"))
        sub = MenuItem("Change Wallpaper", children=[
            MenuItem("Every hour", toggle="radio", checked=True, on_click=lambda: clicked.append("hourly"))])
        tray.set_menu([MenuItem("Next wallpaper in 0:10:00"), MenuItem(separator=True), sub])
        rev, (root_id, _props, kids) = (tray._revision, tray._layout(tray.root, -1))
        self.assertEqual(root_id, 0)
        self.assertEqual(len(kids), 3)
        child = kids[2].unpack()
        self.assertEqual(child[1]["children-display"], "submenu")
        radio = child[2][0]
        self.assertEqual(radio[1]["toggle-type"], "radio")
        self.assertEqual(radio[1]["toggle-state"], 1)
        # the whole layout must fit the D-Bus signature
        GLib.Variant("(u(ia{sv}av))", (rev, tray._layout(tray.root, -1)))
        tray._event(radio[0], "clicked")
        ctx = GLib.MainContext.default()
        while ctx.pending():
            ctx.iteration(False)
        self.assertEqual(clicked, ["hourly"])

    def test_underscores_are_not_mnemonics(self):
        self.assertEqual(MenuItem("a_b").props()["label"].unpack(), "a__b")


if __name__ == "__main__":
    unittest.main()
