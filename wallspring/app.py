"""GTK4 / libadwaita window for Wallspring."""

from __future__ import annotations

import sys
import threading
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GLib, Gtk  # noqa: E402

from . import APP_ID, APP_NAME, __version__, config, core, history, hostenv, integrate, timer  # noqa: E402
from .sources import SOURCES, UnsplashSource  # noqa: E402

INTERVAL_LABELS = [
    ("manual", "Only when I ask"),
    ("hourly", "Every hour"),
    ("3hours", "Every 3 hours"),
    ("daily", "Every day"),
    ("weekly", "Every week"),
]
UNSPLASH_KEY_URL = "https://unsplash.com/oauth/applications"
NASA_KEY_URL = "https://api.nasa.gov/"


def run_in_thread(work, done):
    """Run work() off the main loop, then done(result, error) on it."""
    def target():
        try:
            res, err = work(), None
        except Exception as e:  # shown to the user
            res, err = None, e
        GLib.idle_add(lambda: (done(res, err), False)[1])
    threading.Thread(target=target, daemon=True).start()


def load_texture(path: str, width: int, height: int, done):
    def work():
        pb = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, width, height, True)
        return Gdk.Texture.new_for_pixbuf(pb)
    run_in_thread(work, lambda tex, err: done(tex if not err else None))


def credit_markup(photo: dict) -> str:
    esc = GLib.markup_escape_text
    src = SOURCES.get(photo.get("source", ""))
    src_name = src.name if src else photo.get("source", "")
    parts = []
    if photo.get("author"):
        author = esc(photo["author"])
        if photo.get("author_url"):
            author = f'<a href="{esc(photo["author_url"])}">{author}</a>'
        parts.append(f"Photo by {author}")
    if photo.get("source") == "unsplash":
        parts.append('on <a href="https://unsplash.com/?utm_source=wallspring&amp;utm_medium=referral">Unsplash</a>')
    elif src_name:
        parts.append(f"from {esc(src_name)}")
    return " ".join(parts)


def schedule_text(cfg: dict) -> str:
    due = core.next_change(cfg)
    if due is None:
        return "Automatic changes are off"
    label = dict(INTERVAL_LABELS).get(cfg.get("interval"), "").lower()
    if not (timer.is_enabled() and timer.is_active()):
        return f"Set to change {label}, but the background timer is not running. Reopen Wallspring to retry."
    when = GLib.DateTime.new_from_unix_local(int(max(due, 0)))
    now = GLib.DateTime.new_now_local()
    if due <= now.to_unix():
        nxt = "within 15 minutes"
    elif when.get_day_of_year() == now.get_day_of_year() and when.get_year() == now.get_year():
        nxt = "today at " + when.format("%H:%M")
    elif when.difference(now) < 2 * 86400 * 1_000_000:
        nxt = "tomorrow at " + when.format("%H:%M")
    else:
        nxt = when.format("%A %e %B at %H:%M").replace("  ", " ")
    return f"Changes {label}. Next change {nxt}"


def extension_state() -> str:
    """State of the top-bar extension: active, off, error, old, login (needs a new login) or missing."""
    if not (integrate.extension_dir() / "metadata.json").exists():
        return "missing"
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        res = bus.call_sync("org.gnome.Shell.Extensions", "/org/gnome/Shell/Extensions",
                            "org.gnome.Shell.Extensions", "GetExtensionInfo",
                            GLib.Variant("(s)", (integrate.EXTENSION_UUID,)), GLib.VariantType("(a{sv})"),
                            Gio.DBusCallFlags.NONE, 2000, None)
        info = res.unpack()[0]
    except GLib.Error:
        return "missing"  # not GNOME Shell
    if not info:
        return "login"
    state = int(info.get("state", 0))
    if state == 1:
        return "active"
    if state == 3:
        return "error"
    if state == 4:
        return "old"
    return "off"


def enable_extension_now() -> None:
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        bus.call_sync("org.gnome.Shell.Extensions", "/org/gnome/Shell/Extensions",
                      "org.gnome.Shell.Extensions", "EnableExtension",
                      GLib.Variant("(s)", (integrate.EXTENSION_UUID,)), None,
                      Gio.DBusCallFlags.NONE, 2000, None)
    except GLib.Error:
        pass
    integrate.enable_extension()


EXTENSION_BANNERS = {
    "login": ("Log out and back in to see Wallspring and its countdown in the top bar", None),
    "off": ("The Wallspring top-bar menu is turned off", "Turn On"),
    "error": ("The Wallspring top-bar menu could not start. Log out and back in to retry", None),
    "old": ("The Wallspring top-bar menu does not support this GNOME version yet", None),
}


class MainWindow(Adw.ApplicationWindow):
    def __init__(self, app: "WallspringApp"):
        super().__init__(application=app, title=APP_NAME, default_width=860, default_height=680)
        self.app = app
        self.busy = False

        self.toasts = Adw.ToastOverlay()
        view = Adw.ToolbarView()
        header = Adw.HeaderBar()
        view.add_top_bar(header)

        menu = Gio.Menu()
        menu.append("Open Download Folder", "app.open-folder")
        menu.append("Preferences", "app.preferences")
        menu.append(f"About {APP_NAME}", "app.about")
        header.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu,
                                       tooltip_text="Main Menu"))

        self.source_dd = Gtk.DropDown.new_from_strings([c.name for c in SOURCES.values()])
        self.source_dd.set_tooltip_text("Photo source")
        self.source_dd.connect("notify::selected", self._on_source_changed)
        header.pack_start(self.source_dd)

        self.banner = Adw.Banner()
        self.banner.connect("button-clicked", self._on_banner)
        view.add_top_bar(self.banner)

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18,
                       margin_top=18, margin_bottom=18, margin_start=18, margin_end=18)

        frame = Gtk.Overlay()
        self.preview = Gtk.Picture(content_fit=Gtk.ContentFit.COVER, can_shrink=True,
                                   height_request=300, hexpand=True)
        self.preview.add_css_class("card")
        self.preview.set_overflow(Gtk.Overflow.HIDDEN)
        frame.set_child(self.preview)
        self.spinner = Gtk.Spinner(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER,
                                   width_request=48, height_request=48)
        frame.add_overlay(self.spinner)
        self.empty = Adw.StatusPage(icon_name="preferences-desktop-wallpaper-symbolic",
                                    title="No wallpaper yet",
                                    description="Press Next Wallpaper to get your first one.")
        frame.add_overlay(self.empty)
        body.append(frame)

        info = Gtk.Box(spacing=12)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True)
        self.title_lbl = Gtk.Label(xalign=0, wrap=True, css_classes=["title-3"])
        self.credit_lbl = Gtk.Label(xalign=0, wrap=True, use_markup=True)
        self.location_lbl = Gtk.Label(xalign=0, wrap=True, css_classes=["dim-label"])
        for w in (self.title_lbl, self.credit_lbl, self.location_lbl):
            text.append(w)
        info.append(text)
        self.view_btn = Gtk.Button(icon_name="web-browser-symbolic", tooltip_text="View online",
                                   valign=Gtk.Align.CENTER, css_classes=["flat"])
        self.view_btn.connect("clicked", self._on_view_online)
        info.append(self.view_btn)
        self.next_btn = Gtk.Button(label="Next Wallpaper", valign=Gtk.Align.CENTER,
                                   css_classes=["suggested-action", "pill"])
        self.next_btn.connect("clicked", lambda *_: self.next_wallpaper())
        info.append(self.next_btn)
        body.append(info)

        self.schedule_lbl = Gtk.Label(xalign=0, css_classes=["dim-label", "caption"])
        body.append(self.schedule_lbl)

        hist_title = Gtk.Label(label="Earlier wallpapers", xalign=0, css_classes=["heading"])
        body.append(hist_title)
        self.flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True,
                                min_children_per_line=2, max_children_per_line=6,
                                column_spacing=12, row_spacing=12)
        self.flow.connect("child-activated", self._on_history_activated)
        body.append(self.flow)

        scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
        clamp = Adw.Clamp(maximum_size=1000, child=body)
        scroller.set_child(clamp)
        view.set_content(scroller)
        self.toasts.set_child(view)
        self.set_content(self.toasts)

        self.set_busy(False)
        self.sync_source()
        self.refresh_view()

    # ---- state -------------------------------------------------------
    def sync_source(self):
        keys = list(SOURCES)
        cur = self.app.cfg.get("source", "bing")
        self._syncing = True
        self.source_dd.set_selected(keys.index(cur) if cur in keys else 0)
        self._syncing = False

    def toast(self, msg: str):
        self.toasts.add_toast(Adw.Toast(title=msg, timeout=5))

    def set_busy(self, busy: bool):
        self.busy = busy
        self.next_btn.set_sensitive(not busy)
        self.spinner.set_spinning(busy)
        self.spinner.set_visible(busy)

    def refresh_view(self):
        entry = history.current()
        self.current = entry
        self.empty.set_visible(entry is None)
        self.view_btn.set_visible(bool(entry and entry["photo"].get("page_url")))
        if entry:
            ph = entry["photo"]
            self.title_lbl.set_label(ph.get("title") or "Untitled")
            self.credit_lbl.set_markup(credit_markup(ph))
            self.location_lbl.set_label(ph.get("location") or "")
            self.location_lbl.set_visible(bool(ph.get("location")))
            if Path(entry["path"]).exists():
                load_texture(entry["path"], 1600, 900, self.preview.set_paintable)
        else:
            self.title_lbl.set_label("")
            self.credit_lbl.set_label("")
            self.location_lbl.set_visible(False)
        self.schedule_lbl.set_label(schedule_text(self.app.cfg))
        self._fill_history()

    def _fill_history(self):
        while (child := self.flow.get_first_child()) is not None:
            self.flow.remove(child)
        for entry in history.load()[1:25]:
            if not Path(entry.get("path", "")).exists():
                continue
            pic = Gtk.Picture(content_fit=Gtk.ContentFit.COVER, width_request=150,
                              height_request=90, can_shrink=True, css_classes=["card"])
            pic.set_overflow(Gtk.Overflow.HIDDEN)
            pic.set_tooltip_text(entry["photo"].get("title") or "")
            load_texture(entry["path"], 320, 180, pic.set_paintable)
            child = Gtk.FlowBoxChild(child=pic)
            child.entry = entry
            self.flow.append(child)

    def update_banner(self):
        state = extension_state()
        title, button = EXTENSION_BANNERS.get(state, ("", None))
        self.banner.set_title(title)
        self.banner.set_button_label(button)
        self.banner.set_revealed(bool(title))

    def _on_banner(self, *_):
        enable_extension_now()
        GLib.timeout_add(800, lambda: (self.update_banner(), False)[1])

    # ---- actions -----------------------------------------------------
    def next_wallpaper(self):
        if self.busy:
            return
        self.set_busy(True)
        cfg = dict(self.app.cfg)
        run_in_thread(lambda: core.refresh(cfg), self._after_change)

    def _after_change(self, _res, err):
        self.set_busy(False)
        self.app.cfg = config.load()
        if err:
            self.toast(str(err))
        self.refresh_view()

    def _on_history_activated(self, _flow, child):
        if self.busy:
            return
        self.set_busy(True)
        entry = child.entry
        run_in_thread(lambda: core.apply_entry(entry), self._after_change)

    def _on_view_online(self, *_):
        if self.current and self.current["photo"].get("page_url"):
            Gtk.UriLauncher.new(self.current["photo"]["page_url"]).launch(self, None, None, None)

    def _on_source_changed(self, dd, _pspec):
        if getattr(self, "_syncing", False):
            return
        key = list(SOURCES)[dd.get_selected()]
        if key == self.app.cfg.get("source"):
            return
        self.app.update_cfg(source=key)
        ok, why = SOURCES[key](self.app.cfg, self.app.secrets).is_ready()
        if not ok:
            toast = Adw.Toast(title=why, button_label="Preferences", action_name="app.preferences",
                              timeout=8)
            self.toasts.add_toast(toast)


class PreferencesDialog(Adw.PreferencesDialog):
    def __init__(self, app: "WallspringApp"):
        super().__init__(title="Preferences")
        self.app = app
        cfg = app.cfg

        page = Adw.PreferencesPage(title="General", icon_name="preferences-system-symbolic")
        self.add(page)

        g = Adw.PreferencesGroup(title="Wallpaper")
        page.add(g)
        self.source_row = Adw.ComboRow(title="Source",
                                       model=Gtk.StringList.new([c.name for c in SOURCES.values()]))
        keys = list(SOURCES)
        self.source_row.set_selected(keys.index(cfg["source"]) if cfg["source"] in keys else 0)
        self.source_row.connect("notify::selected",
                                lambda r, _p: self._set(source=keys[r.get_selected()]))
        g.add(self.source_row)

        ivals = [k for k, _ in INTERVAL_LABELS]
        self.interval_row = Adw.ComboRow(title="Change wallpaper",
                                         model=Gtk.StringList.new([v for _, v in INTERVAL_LABELS]))
        self.interval_row.set_selected(ivals.index(cfg["interval"]) if cfg["interval"] in ivals else 3)
        self.interval_row.connect("notify::selected", self._on_interval)
        g.add(self.interval_row)

        fit = ["zoom", "scaled", "spanned", "centered"]
        fit_row = Adw.ComboRow(title="Fit", subtitle="Spanned stretches one photo across all monitors",
                               model=Gtk.StringList.new(["Fill screen", "Fit inside", "Span monitors",
                                                         "Center"]))
        fit_row.set_selected(fit.index(cfg["picture_options"]) if cfg["picture_options"] in fit else 0)
        fit_row.connect("notify::selected", lambda r, _p: self._set(picture_options=fit[r.get_selected()]))
        g.add(fit_row)

        g2 = Adw.PreferencesGroup(title="Downloads")
        page.add(g2)
        self.folder_row = Adw.ActionRow(title="Download folder", subtitle=cfg["download_dir"])
        btn = Gtk.Button(icon_name="folder-open-symbolic", valign=Gtk.Align.CENTER, css_classes=["flat"])
        btn.connect("clicked", self._choose_folder)
        self.folder_row.add_suffix(btn)
        g2.add(self.folder_row)
        keep = Adw.SpinRow.new_with_range(0, 1000, 10)
        keep.set_title("Keep the newest")
        keep.set_subtitle("Older downloads are deleted. 0 keeps everything.")
        keep.set_value(int(cfg["keep_files"]))
        keep.connect("notify::value", lambda r, _p: self._set(keep_files=int(r.get_value())))
        g2.add(keep)

        # ---- sources page
        sp = Adw.PreferencesPage(title="Sources", icon_name="image-x-generic-symbolic")
        self.add(sp)

        ug = Adw.PreferencesGroup(
            title="Unsplash",
            description="Unsplash needs your own free Access Key. Create an app at "
                        f'<a href="{UNSPLASH_KEY_URL}">unsplash.com/oauth/applications</a> '
                        "and paste its Access Key here. It is stored in GNOME Keyring.")
        sp.add(ug)
        key_row = Adw.PasswordEntryRow(title="Access Key", show_apply_button=True)
        key_row.set_text(app.secrets.get("unsplash_key", ""))
        key_row.connect("apply", lambda r: self._save_secret("unsplash_key", r.get_text()))
        ug.add(key_row)

        self.topic_row = Adw.ComboRow(title="Theme", subtitle="Unsplash topic")
        self._topics: list[tuple[str, str]] = [("", "Any")]
        if cfg.get("unsplash_topic"):
            self._topics.append((cfg["unsplash_topic"], cfg.get("unsplash_topic_title") or "Saved theme"))
        self._set_topics(self._topics, cfg.get("unsplash_topic", ""))
        self.topic_row.connect("notify::selected", self._on_topic)
        reload_btn = Gtk.Button(icon_name="view-refresh-symbolic", valign=Gtk.Align.CENTER,
                                tooltip_text="Load themes from Unsplash", css_classes=["flat"])
        reload_btn.connect("clicked", lambda *_: self._load_topics())
        self.topic_row.add_suffix(reload_btn)
        ug.add(self.topic_row)

        ug.add(self._entry("Search words", "unsplash_query",
                           "Used when no theme or collection is set"))
        ug.add(self._entry("Collection IDs", "unsplash_collections",
                           "Comma-separated public collection IDs; overrides the theme"))

        wg = Adw.PreferencesGroup(title="Wallhaven", description="Only safe-for-work wallpapers are used.")
        sp.add(wg)
        wg.add(self._entry("Search words", "wallhaven_query"))

        ng = Adw.PreferencesGroup(
            title="NASA picture of the day",
            description=f'Works without a key. A free key from <a href="{NASA_KEY_URL}">api.nasa.gov</a> '
                        "raises the request limit.")
        sp.add(ng)
        nasa_key = Adw.PasswordEntryRow(title="API key (optional)", show_apply_button=True)
        nasa_key.set_text(app.secrets.get("nasa_key", ""))
        nasa_key.connect("apply", lambda r: self._save_secret("nasa_key", r.get_text()))
        ng.add(nasa_key)
        modes = ["random", "today"]
        mode_row = Adw.ComboRow(title="Picture", model=Gtk.StringList.new(["Random from the archive",
                                                                           "Today's picture"]))
        mode_row.set_selected(modes.index(cfg["nasa_mode"]) if cfg["nasa_mode"] in modes else 0)
        mode_row.connect("notify::selected", lambda r, _p: self._set(nasa_mode=modes[r.get_selected()]))
        ng.add(mode_row)

        bg = Adw.PreferencesGroup(title="Bing photo of the day")
        sp.add(bg)
        bg.add(self._entry("Region", "bing_market", "For example en-US, en-GB, ja-JP"))

    # ---- helpers ------------------------------------------------------
    def _entry(self, title: str, key: str, subtitle: str = "") -> Adw.EntryRow:
        row = Adw.EntryRow(title=title, show_apply_button=True)
        row.set_text(self.app.cfg.get(key, ""))
        if subtitle:
            row.set_tooltip_text(subtitle)
        row.connect("apply", lambda r: self._set(**{key: r.get_text().strip()}))
        return row

    def _set(self, **kw):
        self.app.update_cfg(**kw)

    def _save_secret(self, name: str, value: str):
        where = config.save_secret(name, value)
        self.app.secrets = config.load_secrets()
        if where == "file":
            self.add_toast(Adw.Toast(title="GNOME Keyring unavailable; key saved to a private file"))
        else:
            self.add_toast(Adw.Toast(title="Key saved" if value.strip() else "Key removed"))

    def _on_interval(self, row, _p):
        key = INTERVAL_LABELS[row.get_selected()][0]
        self._set(interval=key)
        ok, err = timer.ensure(key)
        if not ok:
            self.add_toast(Adw.Toast(title=f"Could not start the background timer: {err or 'unknown error'}"))

    def _choose_folder(self, *_):
        dlg = Gtk.FileDialog(title="Download folder")
        dlg.set_initial_folder(Gio.File.new_for_path(self.app.cfg["download_dir"]))

        def done(d, res):
            try:
                f = d.select_folder_finish(res)
            except GLib.Error:
                return
            if f:
                self._set(download_dir=f.get_path())
                self.folder_row.set_subtitle(f.get_path())
        dlg.select_folder(self.app.props.active_window, None, done)

    def _set_topics(self, topics, selected_id):
        self._loading_topics = True
        self._topics = topics
        self.topic_row.set_model(Gtk.StringList.new([t for _, t in topics]))
        ids = [i for i, _ in topics]
        self.topic_row.set_selected(ids.index(selected_id) if selected_id in ids else 0)
        self._loading_topics = False

    def _load_topics(self):
        src = UnsplashSource(self.app.cfg, self.app.secrets)
        ok, why = src.is_ready()
        if not ok:
            self.add_toast(Adw.Toast(title=why))
            return

        def done(res, err):
            if err:
                self.add_toast(Adw.Toast(title=f"Could not load themes: {err}"))
                return
            self._set_topics([("", "Any")] + res, self.app.cfg.get("unsplash_topic", ""))
        run_in_thread(src.topics, done)

    def _on_topic(self, row, _p):
        if getattr(self, "_loading_topics", False):
            return
        tid, title = self._topics[row.get_selected()]
        self._set(unsplash_topic=tid, unsplash_topic_title=title if tid else "")


class WallspringApp(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.add_main_option("preferences", 0, GLib.OptionFlags.NONE, GLib.OptionArg.NONE,
                             "Open the preferences", None)
        self.cfg = config.load()
        self.secrets = config.load_secrets()
        for name, cb in (("preferences", self.on_preferences), ("about", self.on_about),
                         ("open-folder", self.on_open_folder), ("next", self.on_next),
                         ("quit", lambda *_: self.quit())):
            act = Gio.SimpleAction.new(name, None)
            act.connect("activate", cb)
            self.add_action(act)
        self.set_accels_for_action("app.quit", ["<Ctrl>q"])
        self.set_accels_for_action("app.preferences", ["<Ctrl>comma"])
        self.set_accels_for_action("app.next", ["<Ctrl>n"])

    def do_command_line(self, cmdline):
        self.activate()
        if cmdline.get_options_dict().contains("preferences"):
            self.on_preferences()
        return 0

    def do_activate(self):
        win = self.props.active_window or MainWindow(self)
        win.present()
        self._detect_screen_size()
        appimage = hostenv.appimage_path()
        if appimage:
            integrate.install(appimage)
        else:
            integrate.install_extension(None)
        # Every launch: make sure the background timer matches the setting.
        ok, err = timer.ensure(self.cfg.get("interval", "daily"))
        if isinstance(win, MainWindow):
            if not ok:
                win.toast(f"Could not start the background timer: {err or 'unknown error'}")
            win.refresh_view()
            win.update_banner()

    def _detect_screen_size(self):
        display = Gdk.Display.get_default()
        monitors = display.get_monitors() if display else None
        if not monitors or monitors.get_n_items() == 0:
            return
        w = h = 0
        for i in range(monitors.get_n_items()):
            m = monitors.get_item(i)
            g, s = m.get_geometry(), m.get_scale_factor()
            w, h = max(w, g.width * s), max(h, g.height * s)
        if w and h and (w, h) != (self.cfg.get("width"), self.cfg.get("height")):
            self.update_cfg(width=w, height=h)

    def update_cfg(self, **kw):
        cfg = config.load()
        cfg.update(kw)
        config.save(cfg)
        self.cfg = cfg
        win = self.props.active_window
        if isinstance(win, MainWindow):
            if "source" in kw:
                win.sync_source()
            if "interval" in kw:
                win.refresh_view()

    def on_next(self, *_):
        win = self.props.active_window
        if isinstance(win, MainWindow):
            win.next_wallpaper()

    def on_preferences(self, *_):
        PreferencesDialog(self).present(self.props.active_window)

    def on_open_folder(self, *_):
        path = Path(self.cfg["download_dir"]).expanduser()
        path.mkdir(parents=True, exist_ok=True)
        Gtk.FileLauncher.new(Gio.File.new_for_path(str(path))).launch(self.props.active_window, None,
                                                                      None, None)

    def on_about(self, *_):
        about = Adw.AboutDialog(
            application_name=APP_NAME, application_icon=APP_ID, version=__version__,
            developer_name="hfzwhd", license_type=Gtk.License.MIT_X11,
            website="https://github.com/hfzwhd/wallspring",
            comments="Fresh desktop wallpapers from Unsplash, Bing, NASA and Wallhaven.\n"
                     "Not affiliated with Unsplash, Microsoft, NASA or Wallhaven.")
        about.present(self.props.active_window)


def main() -> int:
    return WallspringApp().run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
