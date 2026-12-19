// Wallspring in the GNOME top bar.
//
// Shows a live countdown to the next wallpaper change next to the Wallspring icon, and
// a menu with the current wallpaper, earlier ones, and quick settings. It reads the
// app's settings and history files and runs `wallspring-cli` for every change, so the
// app and the background timer stay the single source of truth.

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import St from 'gi://St';

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';

const APP_ID = 'io.github.hfzwhd.Wallspring';
const CONFIG_DIR = GLib.build_filenamev([GLib.get_user_config_dir(), 'wallspring']);
const DATA_DIR = GLib.build_filenamev([GLib.get_user_data_dir(), 'wallspring']);
const THUMBS_DIR = GLib.build_filenamev([DATA_DIR, 'thumbs']);
const RECENT = 6;            // earlier wallpapers shown in the menu
const RETRY_SECONDS = 300;   // wait this long before trying a failed change again

const INTERVALS = [
    ['manual', 'Only when I ask', 0],
    ['hourly', 'Every hour', 3600],
    ['3hours', 'Every 3 hours', 3 * 3600],
    ['daily', 'Every day', 86400],
    ['weekly', 'Every week', 7 * 86400],
];
const SOURCES = [
    ['bing', 'Bing photo of the day'],
    ['unsplash', 'Unsplash'],
    ['nasa', 'NASA picture of the day'],
    ['wallhaven', 'Wallhaven'],
];
const DEFAULTS = {source: 'bing', interval: 'daily', last_change: 0, panel_countdown: true,
    download_dir: GLib.build_filenamev([GLib.get_home_dir(), 'Pictures', 'Wallspring'])};

function readJson(path, fallback) {
    try {
        const [, bytes] = Gio.File.new_for_path(path).load_contents(null);
        return JSON.parse(new TextDecoder().decode(bytes));
    } catch {
        return fallback;
    }
}

/** When the next automatic change is due (epoch seconds), or null when off. Same rules as core.next_change. */
export function nextChange(cfg) {
    const iv = INTERVALS.find(i => i[0] === cfg.interval);
    if (!iv || iv[2] === 0)
        return null;
    const last = Number(cfg.last_change) || 0;
    if (last <= 0)
        return 0;
    if (cfg.interval === 'daily' || cfg.interval === 'weekly') {
        const d = GLib.DateTime.new_from_unix_local(Math.floor(last));
        const midnight = GLib.DateTime.new_local(d.get_year(), d.get_month(), d.get_day_of_month(), 0, 0, 0);
        return midnight.add_days(cfg.interval === 'daily' ? 1 : 7).to_unix();
    }
    return last + iv[2];
}

/** "4:05:09", or "3d 4:05:09" when a day or more is left. */
export function formatLeft(seconds) {
    const t = Math.max(0, Math.floor(seconds));
    const d = Math.floor(t / 86400), h = Math.floor(t % 86400 / 3600);
    const m = Math.floor(t % 3600 / 60), s = t % 60;
    const p = n => String(n).padStart(2, '0');
    return `${d > 0 ? `${d}d ` : ''}${h}:${p(m)}:${p(s)}`;
}

function vbox(props = {}) {
    const box = new St.BoxLayout(props);
    if ('orientation' in box)
        box.orientation = Clutter.Orientation.VERTICAL;
    else
        box.vertical = true;
    return box;
}

function cssUrl(path) {
    return `url("${Gio.File.new_for_path(path).get_uri()}")`;
}

function thumbFor(imagePath) {
    const base = GLib.path_get_basename(imagePath);
    const dot = base.lastIndexOf('.');
    return GLib.build_filenamev([THUMBS_DIR, `${dot > 0 ? base.slice(0, dot) : base}.jpg`]);
}

const WallspringIndicator = GObject.registerClass(
class WallspringIndicator extends PanelMenu.Button {
    _init(ext) {
        super._init(0.5, 'Wallspring');
        this._ext = ext;
        this._cfg = {...DEFAULTS};
        this._history = [];
        this._busy = false;
        this._retryAt = 0;
        this._timerOk = true;
        this._thumbsAsked = false;
        this._cancellable = new Gio.Cancellable();
        this._sources = [];

        const panelBox = new St.BoxLayout({style_class: 'panel-status-menu-box'});
        this._icon = new St.Icon({
            gicon: Gio.icon_new_for_string(`${ext.path}/icons/wallspring-symbolic.svg`),
            style_class: 'system-status-icon',
        });
        this._panelLabel = new St.Label({style_class: 'wallspring-panel-label', y_align: Clutter.ActorAlign.CENTER});
        panelBox.add_child(this._icon);
        panelBox.add_child(this._panelLabel);
        this.add_child(panelBox);

        this.menu.box.add_style_class_name('wallspring-menu');
        this._buildMenu();
        this.menu.connect('open-state-changed', (_m, open) => {
            if (open) {
                this._checkTimer();
                this._tick();
            }
        });

        this._watch(CONFIG_DIR, 'config.json');
        this._watch(DATA_DIR, 'history.json');
        this._reload();
        this._checkTimer();

        this._addSource(GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 1, () => {
            this._tick();
            return GLib.SOURCE_CONTINUE;
        }));
        this._addSource(GLib.timeout_add_seconds(GLib.PRIORITY_LOW, 60, () => {
            this._checkTimer();
            return GLib.SOURCE_CONTINUE;
        }));
    }

    // ---- menu --------------------------------------------------------------
    _buildMenu() {
        const header = new PopupMenu.PopupBaseMenuItem({activate: false, hover: false, can_focus: false});
        const hbox = new St.BoxLayout({style_class: 'wallspring-header', x_expand: true});
        hbox.add_child(new St.Icon({
            gicon: new Gio.ThemedIcon({name: APP_ID}),
            icon_size: 20, y_align: Clutter.ActorAlign.CENTER,
        }));
        hbox.add_child(new St.Label({text: 'Wallspring', style_class: 'wallspring-header-title',
            x_expand: true, y_align: Clutter.ActorAlign.CENTER}));
        hbox.add_child(this._iconButton('folder-pictures-symbolic', 'Open download folder',
            () => this._openFolder()));
        hbox.add_child(this._iconButton('emblem-system-symbolic', 'Preferences',
            () => this._launch('preferences')));
        header.add_child(hbox);
        this.menu.addMenuItem(header);

        // Current wallpaper
        const photoItem = new PopupMenu.PopupBaseMenuItem({activate: false, hover: false, can_focus: false});
        this._photo = new St.Widget({style_class: 'wallspring-photo', layout_manager: new Clutter.BinLayout(),
            x_expand: true});
        const caption = vbox({style_class: 'wallspring-caption', x_expand: true, y_expand: true,
            x_align: Clutter.ActorAlign.FILL, y_align: Clutter.ActorAlign.END});
        this._title = new St.Label({style_class: 'wallspring-title'});
        this._credit = new St.Label({style_class: 'wallspring-credit'});
        caption.add_child(this._title);
        caption.add_child(this._credit);
        this._photo.add_child(caption);
        this._empty = new St.Label({text: 'No wallpaper yet', style_class: 'wallspring-empty',
            x_align: Clutter.ActorAlign.CENTER, y_align: Clutter.ActorAlign.CENTER});
        this._photo.add_child(this._empty);
        photoItem.add_child(this._photo);
        this.menu.addMenuItem(photoItem);

        // Countdown and Next button
        const countItem = new PopupMenu.PopupBaseMenuItem({activate: false, hover: false, can_focus: false});
        const row = new St.BoxLayout({x_expand: true, style_class: 'wallspring-count-row'});
        const texts = vbox({x_expand: true, y_align: Clutter.ActorAlign.CENTER});
        this._countCaption = new St.Label({text: 'Next wallpaper in', style_class: 'wallspring-dim'});
        this._countdown = new St.Label({style_class: 'wallspring-countdown'});
        const status = new St.BoxLayout({style_class: 'wallspring-status'});
        this._dot = new St.Widget({style_class: 'wallspring-dot', y_align: Clutter.ActorAlign.CENTER});
        this._statusLabel = new St.Label({style_class: 'wallspring-dim', y_align: Clutter.ActorAlign.CENTER});
        status.add_child(this._dot);
        status.add_child(this._statusLabel);
        texts.add_child(this._countCaption);
        texts.add_child(this._countdown);
        texts.add_child(status);
        row.add_child(texts);
        this._nextLabel = new St.Label({text: 'Next', y_align: Clutter.ActorAlign.CENTER});
        const nextBox = new St.BoxLayout({style_class: 'wallspring-next-box'});
        nextBox.add_child(new St.Icon({icon_name: 'view-refresh-symbolic', icon_size: 16}));
        nextBox.add_child(this._nextLabel);
        this._nextButton = new St.Button({child: nextBox, style_class: 'button wallspring-next',
            y_align: Clutter.ActorAlign.CENTER, can_focus: true});
        this._nextButton.connect('clicked', () => this._run(['next'], true));
        row.add_child(this._nextButton);
        countItem.add_child(row);
        this.menu.addMenuItem(countItem);

        this._fixItem = new PopupMenu.PopupMenuItem('Background timer is off. Turn it on');
        this._fixItem.connect('activate', () => this._run(['setup'], false).then(() => this._checkTimer()));
        this.menu.addMenuItem(this._fixItem);

        // Earlier wallpapers
        this._recentItem = new PopupMenu.PopupBaseMenuItem({activate: false, hover: false, can_focus: false});
        const recentBox = vbox({x_expand: true, style_class: 'wallspring-recent'});
        recentBox.add_child(new St.Label({text: 'Earlier wallpapers', style_class: 'wallspring-section'}));
        this._thumbs = [];
        for (let r = 0; r < 2; r++) {
            const line = new St.BoxLayout({style_class: 'wallspring-thumb-row'});
            for (let c = 0; c < 3; c++) {
                const b = new St.Button({style_class: 'wallspring-thumb', can_focus: true});
                b.connect('clicked', () => {
                    if (b._entry)
                        this._run(['apply', b._entry.path], true);
                });
                line.add_child(b);
                this._thumbs.push(b);
            }
            recentBox.add_child(line);
        }
        this._recentItem.add_child(recentBox);
        this.menu.addMenuItem(this._recentItem);

        this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());

        this._intervalMenu = new PopupMenu.PopupSubMenuMenuItem('Change wallpaper');
        this._intervalItems = INTERVALS.map(([key, label]) => {
            const it = this._intervalMenu.menu.addAction(label, () => this._run(['set', 'interval', key], false));
            it._key = key;
            return it;
        });
        this.menu.addMenuItem(this._intervalMenu);

        this._sourceMenu = new PopupMenu.PopupSubMenuMenuItem('Source');
        this._sourceItems = SOURCES.map(([key, label]) => {
            const it = this._sourceMenu.menu.addAction(label, () => this._run(['set', 'source', key], false));
            it._key = key;
            return it;
        });
        this.menu.addMenuItem(this._sourceMenu);

        this._countSwitch = new PopupMenu.PopupSwitchMenuItem('Countdown in top bar', true);
        this._countSwitch.connect('toggled', (_i, on) => {
            this._cfg.panel_countdown = on;
            this._tick();
            this._run(['set', 'panel_countdown', on ? 'true' : 'false'], false);
        });
        this.menu.addMenuItem(this._countSwitch);

        this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
        this.menu.addAction('Open Wallspring', () => this._launch(null));
    }

    _iconButton(iconName, tooltip, cb) {
        const b = new St.Button({style_class: 'icon-button wallspring-icon-button', can_focus: true,
            accessible_name: tooltip, child: new St.Icon({icon_name: iconName, icon_size: 16})});
        b.connect('clicked', () => {
            this.menu.close();
            cb();
        });
        return b;
    }

    // ---- state -------------------------------------------------------------
    _watch(dir, name) {
        GLib.mkdir_with_parents(dir, 0o755);
        const mon = Gio.File.new_for_path(dir).monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, null);
        mon.connect('changed', (_m, file, other) => {
            if (file?.get_basename() === name || other?.get_basename() === name)
                this._queueReload();
        });
        (this._monitors ??= []).push(mon);
    }

    _queueReload() {
        if (this._reloadId)
            return;
        this._reloadId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 250, () => {
            this._reloadId = 0;
            this._reload();
            return GLib.SOURCE_REMOVE;
        });
    }

    _reload() {
        this._cfg = {...DEFAULTS, ...readJson(`${CONFIG_DIR}/config.json`, {})};
        const hist = readJson(`${DATA_DIR}/history.json`, []);
        this._history = Array.isArray(hist) ? hist : [];
        this._retryAt = 0;

        const cur = this._history[0];
        this._empty.visible = !cur;
        this._title.get_parent().visible = !!cur;
        let missing = false;
        if (cur) {
            const ph = cur.photo ?? {};
            this._title.text = ph.title || 'Untitled';
            const src = SOURCES.find(s => s[0] === ph.source);
            this._credit.text = [ph.author ? `Photo by ${ph.author}` : '', src ? `${ph.author ? 'on' : 'from'} ${src[1]}` : '']
                .filter(Boolean).join(' ');
            const t = thumbFor(cur.path ?? '');
            missing ||= this._setBackground(this._photo, t);
        } else {
            this._photo.set_style(null);
        }

        const earlier = this._history.slice(1).filter(e => e.path && GLib.file_test(e.path, GLib.FileTest.EXISTS))
            .slice(0, RECENT);
        this._recentItem.visible = earlier.length > 0;
        this._thumbs.forEach((b, i) => {
            const e = earlier[i];
            b._entry = e ?? null;
            b.visible = !!e;
            b.reactive = !!e;
            if (e) {
                missing ||= this._setBackground(b, thumbFor(e.path));
                b.accessible_name = e.photo?.title || 'Earlier wallpaper';
            }
        });
        if (missing && !this._thumbsAsked) {
            this._thumbsAsked = true;
            this._run(['thumbs'], false).then(() => this._reload());
        }

        const iv = INTERVALS.find(i => i[0] === this._cfg.interval) ?? INTERVALS[3];
        this._intervalMenu.label.text = `Change wallpaper: ${iv[1]}`;
        for (const it of this._intervalItems)
            it.setOrnament(it._key === iv[0] ? PopupMenu.Ornament.DOT : PopupMenu.Ornament.NONE);
        const src = SOURCES.find(s => s[0] === this._cfg.source) ?? SOURCES[0];
        this._sourceMenu.label.text = `Source: ${src[1]}`;
        for (const it of this._sourceItems)
            it.setOrnament(it._key === src[0] ? PopupMenu.Ornament.DOT : PopupMenu.Ornament.NONE);
        this._countSwitch.setToggleState(!!this._cfg.panel_countdown);
        this._tick();
    }

    /** Returns true when the thumbnail is missing. */
    _setBackground(actor, thumb) {
        if (!GLib.file_test(thumb, GLib.FileTest.EXISTS)) {
            actor.set_style(null);
            return true;
        }
        actor.set_style(`background-image: ${cssUrl(thumb)};`);
        return false;
    }

    _tick() {
        const due = nextChange(this._cfg);
        const now = GLib.get_real_time() / 1e6;
        const off = due === null;
        let text;
        if (this._busy)
            text = 'Changing…';
        else if (off)
            text = 'Off';
        else if (due <= now)
            text = 'Due now';
        else
            text = formatLeft(due - now);

        this._panelLabel.text = text;
        this._panelLabel.visible = !!this._cfg.panel_countdown && (!off || this._busy);

        this._countdown.text = off && !this._busy ? 'Paused' : text;
        this._countCaption.text = off ? 'Automatic changes' : 'Next wallpaper in';
        const iv = INTERVALS.find(i => i[0] === this._cfg.interval);
        let status;
        if (off) {
            status = 'Off. Use Next for a new one';
        } else {
            const when = GLib.DateTime.new_from_unix_local(Math.max(due, now));
            status = `${iv[1]} · at ${when.format('%H:%M')}`;
            if (due > now + 86400)
                status = `${iv[1]} · ${when.format('%a %H:%M')}`;
        }
        this._statusLabel.text = status;
        this._dot.visible = !off;
        this._dot.set_style_class_name(`wallspring-dot${this._timerOk ? '' : ' warning'}`);
        this._fixItem.visible = !off && !this._timerOk;
        this._nextButton.reactive = !this._busy;
        this._nextLabel.text = this._busy ? 'Changing…' : 'Next';

        // Change it right on time while logged in; the background timer is the backup.
        if (!off && due <= now && !this._busy && now >= this._retryAt) {
            this._retryAt = now + RETRY_SECONDS;
            this._run(['tick'], true);
        }
    }

    // ---- actions -----------------------------------------------------------
    _cli() {
        const own = GLib.build_filenamev([DATA_DIR, 'bin', 'wallspring-cli']);
        if (GLib.file_test(own, GLib.FileTest.IS_EXECUTABLE))
            return own;
        return GLib.find_program_in_path('wallspring-cli');
    }

    _run(args, showBusy) {
        const cli = this._cli();
        if (!cli) {
            Main.notify('Wallspring', 'Open the Wallspring app once to finish setting it up.');
            return Promise.resolve(false);
        }
        if (showBusy) {
            this._busy = true;
            this._tick();
        }
        return new Promise(resolve => {
            const done = (ok, err) => {
                if (this._cancellable.is_cancelled())
                    return resolve(false);
                if (showBusy) {
                    this._busy = false;
                    this._tick();
                }
                if (!ok && err && args[0] !== 'thumbs')
                    Main.notify('Wallspring', err.trim().split('\n').pop().replace(/^wallspring: /, ''));
                resolve(ok);
            };
            try {
                const proc = Gio.Subprocess.new([cli, ...args],
                    Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_PIPE);
                proc.communicate_utf8_async(null, this._cancellable, (p, res) => {
                    try {
                        const [, , stderr] = p.communicate_utf8_finish(res);
                        done(p.get_successful(), stderr);
                    } catch (e) {
                        done(false, e.message);
                    }
                });
            } catch (e) {
                done(false, e.message);
            }
        });
    }

    _checkTimer() {
        try {
            const proc = Gio.Subprocess.new(['systemctl', '--user', 'is-active', '--quiet', 'wallspring.timer'],
                Gio.SubprocessFlags.NONE);
            proc.wait_async(this._cancellable, (p, res) => {
                try {
                    p.wait_finish(res);
                    this._timerOk = p.get_successful();
                    this._tick();
                } catch {}
            });
        } catch {}
    }

    _launch(action) {
        this.menu.close();
        const app = Gio.DesktopAppInfo.new(`${APP_ID}.desktop`);
        if (!app) {
            Main.notify('Wallspring', 'The Wallspring app was not found. Open the AppImage once to add it.');
            return;
        }
        const ctx = global.create_app_launch_context(0, -1);
        if (action && app.has_action?.(action))
            app.launch_action(action, ctx);
        else
            app.launch([], ctx);
    }

    _openFolder() {
        const dir = this._cfg.download_dir.replace(/^~(?=\/|$)/, GLib.get_home_dir());
        GLib.mkdir_with_parents(dir, 0o755);
        try {
            Gio.AppInfo.launch_default_for_uri(Gio.File.new_for_path(dir).get_uri(),
                global.create_app_launch_context(0, -1));
        } catch (e) {
            Main.notify('Wallspring', e.message);
        }
    }

    _addSource(id) {
        this._sources.push(id);
    }

    destroy() {
        this._cancellable.cancel();
        for (const id of this._sources)
            GLib.source_remove(id);
        this._sources = [];
        if (this._reloadId)
            GLib.source_remove(this._reloadId);
        this._reloadId = 0;
        for (const m of this._monitors ?? [])
            m.cancel();
        this._monitors = [];
        super.destroy();
    }
});

export default class WallspringExtension extends Extension {
    enable() {
        this._indicator = new WallspringIndicator(this);
        Main.panel.addToStatusArea(this.uuid, this._indicator);
    }

    disable() {
        this._indicator?.destroy();
        this._indicator = null;
    }
}
