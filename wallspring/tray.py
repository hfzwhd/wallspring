"""Wallspring's top-bar (system tray) icon, countdown and menu.

Uses the StatusNotifierItem and dbusmenu D-Bus interfaces, which Ubuntu's built-in
"Ubuntu AppIndicators" support (and KDE, and the AppIndicator extension elsewhere)
show in the top bar. The countdown is the item's label, next to the icon.
"""

from __future__ import annotations

import os
from typing import Callable

from gi.repository import Gio, GLib

SNI_XML = """
<node>
  <interface name="org.kde.StatusNotifierItem">
    <property name="Category" type="s" access="read"/>
    <property name="Id" type="s" access="read"/>
    <property name="Title" type="s" access="read"/>
    <property name="Status" type="s" access="read"/>
    <property name="WindowId" type="i" access="read"/>
    <property name="IconName" type="s" access="read"/>
    <property name="IconThemePath" type="s" access="read"/>
    <property name="AttentionIconName" type="s" access="read"/>
    <property name="OverlayIconName" type="s" access="read"/>
    <property name="ToolTip" type="(sa(iiay)ss)" access="read"/>
    <property name="ItemIsMenu" type="b" access="read"/>
    <property name="Menu" type="o" access="read"/>
    <property name="XAyatanaLabel" type="s" access="read"/>
    <property name="XAyatanaLabelGuide" type="s" access="read"/>
    <property name="XAyatanaOrderingIndex" type="u" access="read"/>
    <method name="ContextMenu"><arg name="x" type="i" direction="in"/><arg name="y" type="i" direction="in"/></method>
    <method name="Activate"><arg name="x" type="i" direction="in"/><arg name="y" type="i" direction="in"/></method>
    <method name="SecondaryActivate"><arg name="x" type="i" direction="in"/><arg name="y" type="i" direction="in"/></method>
    <method name="Scroll"><arg name="delta" type="i" direction="in"/><arg name="orientation" type="s" direction="in"/></method>
    <signal name="NewTitle"/>
    <signal name="NewIcon"/>
    <signal name="NewToolTip"/>
    <signal name="NewStatus"><arg name="status" type="s"/></signal>
    <signal name="XAyatanaNewLabel"><arg name="label" type="s"/><arg name="guide" type="s"/></signal>
  </interface>
</node>
"""

MENU_XML = """
<node>
  <interface name="com.canonical.dbusmenu">
    <property name="Version" type="u" access="read"/>
    <property name="TextDirection" type="s" access="read"/>
    <property name="Status" type="s" access="read"/>
    <property name="IconThemePath" type="as" access="read"/>
    <method name="GetLayout">
      <arg name="parentId" type="i" direction="in"/>
      <arg name="recursionDepth" type="i" direction="in"/>
      <arg name="propertyNames" type="as" direction="in"/>
      <arg name="revision" type="u" direction="out"/>
      <arg name="layout" type="(ia{sv}av)" direction="out"/>
    </method>
    <method name="GetGroupProperties">
      <arg name="ids" type="ai" direction="in"/>
      <arg name="propertyNames" type="as" direction="in"/>
      <arg name="properties" type="a(ia{sv})" direction="out"/>
    </method>
    <method name="GetProperty">
      <arg name="id" type="i" direction="in"/>
      <arg name="name" type="s" direction="in"/>
      <arg name="value" type="v" direction="out"/>
    </method>
    <method name="Event">
      <arg name="id" type="i" direction="in"/>
      <arg name="eventId" type="s" direction="in"/>
      <arg name="data" type="v" direction="in"/>
      <arg name="timestamp" type="u" direction="in"/>
    </method>
    <method name="EventGroup">
      <arg name="events" type="a(isvu)" direction="in"/>
      <arg name="idErrors" type="ai" direction="out"/>
    </method>
    <method name="AboutToShow">
      <arg name="id" type="i" direction="in"/>
      <arg name="needUpdate" type="b" direction="out"/>
    </method>
    <method name="AboutToShowGroup">
      <arg name="ids" type="ai" direction="in"/>
      <arg name="updatesNeeded" type="ai" direction="out"/>
      <arg name="idErrors" type="ai" direction="out"/>
    </method>
    <signal name="ItemsPropertiesUpdated">
      <arg name="updatedProps" type="a(ia{sv})"/>
      <arg name="removedProps" type="a(ias)"/>
    </signal>
    <signal name="LayoutUpdated">
      <arg name="revision" type="u"/>
      <arg name="parent" type="i"/>
    </signal>
  </interface>
</node>
"""

# Symbolic: GNOME recolours it to match the top bar.
ICON_NAME = "wallspring-tray-symbolic"
ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 16 16">
  <path fill="#2e3436" d="M3.5 1.5A2.5 2.5 0 0 0 1 4v8a2.5 2.5 0 0 0 2.5 2.5h9A2.5 2.5 0 0 0 15 12V4a2.5 2.5 0 0 0-2.5-2.5h-9zm0 1.5h9a1 1 0 0 1 1 1v5.3c-1.6-.5-2.9.2-4.1.9-1.3.7-2.4 1.3-3.9.6-1.1-.5-2.3-.7-3-.5V4a1 1 0 0 1 1-1zm7 1a1.5 1.5 0 1 0 0 3 1.5 1.5 0 0 0 0-3z"/>
</svg>
"""

ITEM_PATH = "/StatusNotifierItem"
MENU_PATH = "/MenuBar"
WATCHER = "org.kde.StatusNotifierWatcher"


class MenuItem:
    """One dbusmenu entry. `on_click` runs when the user picks it."""

    def __init__(self, label: str = "", *, on_click: Callable[[], None] | None = None,
                 separator: bool = False, enabled: bool = True, toggle: str = "",
                 checked: bool = False, icon_data: bytes | None = None,
                 icon_name: str = "", children: list["MenuItem"] | None = None):
        self.label = label
        self.on_click = on_click
        self.separator = separator
        self.enabled = enabled
        self.toggle = toggle          # "", "checkmark" or "radio"
        self.checked = checked
        self.icon_data = icon_data
        self.icon_name = icon_name
        self.children = children or []
        self.id = 0

    def props(self) -> dict[str, GLib.Variant]:
        if self.separator:
            return {"type": GLib.Variant("s", "separator")}
        p = {"label": GLib.Variant("s", self.label.replace("_", "__")),
             "enabled": GLib.Variant("b", self.enabled),
             "visible": GLib.Variant("b", True)}
        if self.toggle:
            p["toggle-type"] = GLib.Variant("s", self.toggle)
            p["toggle-state"] = GLib.Variant("i", 1 if self.checked else 0)
        if self.icon_data:
            p["icon-data"] = GLib.Variant("ay", self.icon_data)
        elif self.icon_name:
            p["icon-name"] = GLib.Variant("s", self.icon_name)
        if self.children:
            p["children-display"] = GLib.Variant("s", "submenu")
        return p


class Tray:
    """A StatusNotifierItem with a label (the countdown) and a dbusmenu menu.

    on_activate runs on a double click of the icon (a single click opens the menu).
    """

    def __init__(self, title: str, on_activate: Callable[[], None]):
        self.title = title
        self.on_activate = on_activate
        self.label = ""
        self.tooltip = title
        self.root = MenuItem(children=[])
        self._items: dict[int, MenuItem] = {}
        self._revision = 1
        self._conn: Gio.DBusConnection | None = None
        self._ids: list[int] = []
        self._owner_id = 0
        self._watch_id = 0
        self.available = False          # a tray host (StatusNotifierWatcher) is running
        self.on_availability: Callable[[bool], None] | None = None
        self.bus_name = f"org.kde.StatusNotifierItem-{os.getpid()}-1"
        self.icon_dir = self._write_icon()

    @staticmethod
    def _write_icon() -> str:
        base = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
        folder = os.path.join(base, "wallspring", "icons")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, ICON_NAME + ".svg")
        try:
            with open(path) as f:
                if f.read() == ICON_SVG:
                    return folder
        except OSError:
            pass
        with open(path, "w") as f:
            f.write(ICON_SVG)
        return folder

    # ---- lifecycle -------------------------------------------------------
    def start(self) -> None:
        self._conn = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        sni = Gio.DBusNodeInfo.new_for_xml(SNI_XML).interfaces[0]
        menu = Gio.DBusNodeInfo.new_for_xml(MENU_XML).interfaces[0]
        self._ids.append(self._conn.register_object(ITEM_PATH, sni, self._sni_call, self._sni_prop, None))
        self._ids.append(self._conn.register_object(MENU_PATH, menu, self._menu_call, self._menu_prop, None))
        self._owner_id = Gio.bus_own_name_on_connection(self._conn, self.bus_name,
                                                        Gio.BusNameOwnerFlags.NONE, None, None)
        self._watch_id = Gio.bus_watch_name_on_connection(
            self._conn, WATCHER, Gio.BusNameWatcherFlags.NONE, self._watcher_up, self._watcher_down)

    def stop(self) -> None:
        if not self._conn:
            return
        for i in self._ids:
            self._conn.unregister_object(i)
        self._ids = []
        if self._owner_id:
            Gio.bus_unown_name(self._owner_id)
        if self._watch_id:
            Gio.bus_unwatch_name(self._watch_id)
        self._owner_id = self._watch_id = 0

    def _watcher_up(self, conn, _name, _owner):
        # Register again whenever the tray host (re)starts, e.g. after GNOME Shell restarts.
        conn.call(WATCHER, "/StatusNotifierWatcher", WATCHER, "RegisterStatusNotifierItem",
                  GLib.Variant("(s)", (self.bus_name,)), None, Gio.DBusCallFlags.NONE, -1, None,
                  self._registered)

    def _registered(self, conn, res):
        try:
            conn.call_finish(res)
            self._set_available(True)
        except GLib.Error:
            self._set_available(False)

    def _watcher_down(self, _conn, _name):
        self._set_available(False)

    def _set_available(self, ok: bool):
        if ok != self.available:
            self.available = ok
            if self.on_availability:
                self.on_availability(ok)

    # ---- updates ---------------------------------------------------------
    def set_label(self, label: str) -> None:
        if label == self.label:
            return
        self.label = label
        self._emit(ITEM_PATH, "org.kde.StatusNotifierItem", "XAyatanaNewLabel",
                   GLib.Variant("(ss)", (label, "")))

    def set_tooltip(self, text: str) -> None:
        if text != self.tooltip:
            self.tooltip = text
            self._emit(ITEM_PATH, "org.kde.StatusNotifierItem", "NewToolTip", None)

    def set_menu(self, items: list[MenuItem]) -> None:
        self.root = MenuItem(children=items)
        self._items = {}
        self._number(self.root, [0])
        self._revision += 1
        self._emit(MENU_PATH, "com.canonical.dbusmenu", "LayoutUpdated",
                   GLib.Variant("(ui)", (self._revision, 0)))

    def update_item(self, item: MenuItem) -> None:
        """Send one item's new label or state without rebuilding the menu."""
        if item.id in self._items:
            self._emit(MENU_PATH, "com.canonical.dbusmenu", "ItemsPropertiesUpdated",
                       GLib.Variant("(a(ia{sv})a(ias))", ([(item.id, item.props())], [])))

    def _number(self, item: MenuItem, counter: list[int]) -> None:
        item.id = counter[0]
        self._items[item.id] = item
        for child in item.children:
            counter[0] += 1
            self._number(child, counter)

    def _emit(self, path, iface, signal, params):
        if self._conn:
            try:
                self._conn.emit_signal(None, path, iface, signal, params)
            except GLib.Error:
                pass

    # ---- StatusNotifierItem ----------------------------------------------
    def _sni_prop(self, _conn, _sender, _path, _iface, name):
        values = {
            "Category": GLib.Variant("s", "ApplicationStatus"),
            "Id": GLib.Variant("s", "wallspring"),
            "Title": GLib.Variant("s", self.title),
            "Status": GLib.Variant("s", "Active"),
            "WindowId": GLib.Variant("i", 0),
            "IconName": GLib.Variant("s", ICON_NAME),
            "IconThemePath": GLib.Variant("s", self.icon_dir),
            "AttentionIconName": GLib.Variant("s", ""),
            "OverlayIconName": GLib.Variant("s", ""),
            "ToolTip": GLib.Variant("(sa(iiay)ss)", ("", [], self.title, self.tooltip)),
            "ItemIsMenu": GLib.Variant("b", False),
            "Menu": GLib.Variant("o", MENU_PATH),
            "XAyatanaLabel": GLib.Variant("s", self.label),
            "XAyatanaLabelGuide": GLib.Variant("s", ""),
            "XAyatanaOrderingIndex": GLib.Variant("u", 0),
        }
        return values.get(name)

    def _sni_call(self, _conn, _sender, _path, _iface, method, _params, invocation):
        if method in ("Activate", "SecondaryActivate"):
            GLib.idle_add(lambda: (self.on_activate(), False)[1])
        invocation.return_value(None)

    # ---- dbusmenu ----------------------------------------------------------
    def _menu_prop(self, _conn, _sender, _path, _iface, name):
        return {
            "Version": GLib.Variant("u", 3),
            "TextDirection": GLib.Variant("s", "ltr"),
            "Status": GLib.Variant("s", "normal"),
            "IconThemePath": GLib.Variant("as", [self.icon_dir]),
        }.get(name)

    def _layout(self, item: MenuItem, depth: int):
        kids = []
        if depth != 0:
            kids = [GLib.Variant("(ia{sv}av)", self._layout(c, depth - 1)) for c in item.children]
        props = item.props() if item.id else {"children-display": GLib.Variant("s", "submenu")}
        return (item.id, props, kids)

    def _menu_call(self, _conn, _sender, _path, _iface, method, params, invocation):
        args = params.unpack()
        if method == "GetLayout":
            parent, depth, _names = args
            item = self._items.get(parent, self.root)
            invocation.return_value(GLib.Variant("(u(ia{sv}av))", (self._revision, self._layout(item, depth))))
        elif method == "GetGroupProperties":
            ids = args[0] or list(self._items)
            out = [(i, self._items[i].props()) for i in ids if i in self._items and i != 0]
            invocation.return_value(GLib.Variant("(a(ia{sv}))", (out,)))
        elif method == "GetProperty":
            item = self._items.get(args[0])
            value = item.props().get(args[1]) if item else None
            invocation.return_value(GLib.Variant("(v)", (value or GLib.Variant("s", ""),)))
        elif method == "Event":
            self._event(args[0], args[1])
            invocation.return_value(None)
        elif method == "EventGroup":
            missing = []
            for item_id, event_id, _data, _ts in args[0]:
                if item_id in self._items:
                    self._event(item_id, event_id)
                else:
                    missing.append(item_id)
            invocation.return_value(GLib.Variant("(ai)", (missing,)))
        elif method == "AboutToShow":
            invocation.return_value(GLib.Variant("(b)", (False,)))
        elif method == "AboutToShowGroup":
            invocation.return_value(GLib.Variant("(aiai)", ([], [])))
        else:
            invocation.return_dbus_error("org.freedesktop.DBus.Error.UnknownMethod", method)

    def _event(self, item_id: int, event_id: str) -> None:
        item = self._items.get(item_id)
        if event_id == "clicked" and item and item.on_click:
            GLib.idle_add(lambda: (item.on_click(), False)[1])
