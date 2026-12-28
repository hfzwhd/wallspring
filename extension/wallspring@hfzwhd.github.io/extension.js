// Wallspring: fresh wallpapers from the GNOME top bar.
//
// The whole app is this top-bar popup: a live countdown next to the icon, and a menu
// with the current wallpaper, Next, earlier wallpapers, the schedule, the source and
// every setting. The work behind it lives in lib/.

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import St from 'gi://St';

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';

import {CONFIG_DIR, DATA_DIR, Engine, FITS, INTERVALS, expandHome, formatLeft, thumbPath} from './lib/engine.js';
import {SOURCES, SOURCE_KEYS} from './lib/sources.js';

const RECENT = 6;            // earlier wallpapers shown in the popup
const RETRY_SECONDS = 300;   // wait this long before retrying a change that failed
const CHANGE_SECONDS = 120;  // give up on a change that takes longer than this
const UNSPLASH_KEY_URL = 'https://unsplash.com/oauth/applications';
const NASA_KEY_URL = 'https://api.nasa.gov/';

function vbox(props = {}) {
    const box = new St.BoxLayout(props);
    if ('orientation' in box)
        box.orientation = Clutter.Orientation.VERTICAL;
    else
        box.vertical = true;
    return box;
}

const cssUrl = path => `url("${Gio.File.new_for_path(path).get_uri()}")`;

function openUri(uri) {
    try {
        Gio.AppInfo.launch_default_for_uri(uri, global.create_app_launch_context(0, -1));
    } catch (e) {
        Main.notify('Wallspring', e.message);
    }
}

function staticItem() {
    return new PopupMenu.PopupBaseMenuItem({activate: false, hover: false, can_focus: false});
}

const WallspringIndicator = GObject.registerClass(
class WallspringIndicator extends PanelMenu.Button {
    _init(ext) {
        super._init(0.5, 'Wallspring');
        this._ext = ext;
        this._engine = new Engine();
        this._retryAt = 0;
        this._lastError = '';
        this._sources = [];
        this._monitors = [];

        const panelBox = new St.BoxLayout({style_class: 'panel-status-menu-box'});
        this._panelIcon = new St.Icon({
            gicon: Gio.icon_new_for_string(`${ext.path}/icons/wallspring-symbolic.svg`),
            style_class: 'system-status-icon',
        });
        panelBox.add_child(this._panelIcon);
        this._panelLabel = new St.Label({style_class: 'wallspring-panel-label', y_align: Clutter.ActorAlign.CENTER});
        panelBox.add_child(this._panelLabel);
        this.add_child(panelBox);
        this._matchTrayIcons();

        this.menu.box.add_style_class_name('wallspring-menu');
        this._buildHeader();
        this._main = new PopupMenu.PopupMenuSection();
        this._settings = new PopupMenu.PopupMenuSection();
        this.menu.addMenuItem(this._main);
        this.menu.addMenuItem(this._settings);
        this._buildMain();
        this._buildSettings();
        this._showSettings(false);
        this.menu.connect('open-state-changed', (_m, open) => {
            if (!open)
                this._showSettings(false);
            this._tick();
        });

        // Pick up changes made to the files elsewhere, such as another session.
        this._watch();
        this._reload();
        this._engine.updateThumbs().then(() => !this._destroyed && this._reload()).catch(() => {});

        this._sources.push(GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 1, () => {
            this._tick();
            return GLib.SOURCE_CONTINUE;
        }));
    }

    // ---- header ----------------------------------------------------------------
    _buildHeader() {
        const item = staticItem();
        const box = new St.BoxLayout({style_class: 'wallspring-header', x_expand: true});
        box.add_child(new St.Icon({
            gicon: Gio.icon_new_for_string(`${this._ext.path}/icons/wallspring.svg`),
            icon_size: 20, y_align: Clutter.ActorAlign.CENTER,
        }));
        this._headerTitle = new St.Label({text: 'Wallspring', style_class: 'wallspring-header-title',
            x_expand: true, y_align: Clutter.ActorAlign.CENTER});
        box.add_child(this._headerTitle);
        this._folderButton = this._iconButton('folder-pictures-symbolic', 'Open download folder', () => {
            this.menu.close();
            const dir = expandHome(this._engine.cfg.download_dir);
            GLib.mkdir_with_parents(dir, 0o755);
            openUri(Gio.File.new_for_path(dir).get_uri());
        });
        box.add_child(this._folderButton);
        this._settingsIcon = new St.Icon({icon_name: 'emblem-system-symbolic', icon_size: 16});
        this._settingsButton = new St.Button({style_class: 'icon-button wallspring-icon-button', can_focus: true,
            accessible_name: 'Settings', child: this._settingsIcon});
        this._settingsButton.connect('clicked', () => this._showSettings(!this._inSettings));
        box.add_child(this._settingsButton);
        item.add_child(box);
        this.menu.addMenuItem(item);
    }

    _iconButton(iconName, name, cb) {
        const b = new St.Button({style_class: 'icon-button wallspring-icon-button', can_focus: true,
            accessible_name: name, child: new St.Icon({icon_name: iconName, icon_size: 16})});
        b.connect('clicked', cb);
        return b;
    }

    _showSettings(on) {
        this._inSettings = on;
        this._main.actor.visible = !on;
        this._settings.actor.visible = on;
        this._headerTitle.text = on ? 'Settings' : 'Wallspring';
        this._settingsIcon.icon_name = on ? 'go-previous-symbolic' : 'emblem-system-symbolic';
        this._settingsButton.accessible_name = on ? 'Back' : 'Settings';
        this._folderButton.visible = !on;
        if (on)
            this._syncSettings();
    }

    // ---- main view ---------------------------------------------------------------
    _buildMain() {
        // Current wallpaper; a click opens its page.
        const photoItem = staticItem();
        this._photo = new St.Button({style_class: 'wallspring-photo', x_expand: true, can_focus: true,
            accessible_name: 'View this photo online'});
        const layer = new St.Widget({layout_manager: new Clutter.BinLayout(), x_expand: true, y_expand: true});
        this._caption = vbox({style_class: 'wallspring-caption', x_expand: true, y_expand: true,
            x_align: Clutter.ActorAlign.FILL, y_align: Clutter.ActorAlign.END});
        this._title = new St.Label({style_class: 'wallspring-title'});
        this._credit = new St.Label({style_class: 'wallspring-credit'});
        this._caption.add_child(this._title);
        this._caption.add_child(this._credit);
        layer.add_child(this._caption);
        this._empty = new St.Label({text: 'No wallpaper yet. Press Next.', style_class: 'wallspring-empty',
            x_align: Clutter.ActorAlign.CENTER, y_align: Clutter.ActorAlign.CENTER});
        layer.add_child(this._empty);
        this._photo.set_child(layer);
        this._photo.connect('clicked', () => {
            const page = this._engine.history[0]?.photo?.page_url;
            if (page) {
                this.menu.close();
                openUri(page);
            }
        });
        photoItem.add_child(this._photo);
        this._main.addMenuItem(photoItem);

        // Countdown and Next
        const countItem = staticItem();
        const row = new St.BoxLayout({x_expand: true, style_class: 'wallspring-count-row'});
        const texts = vbox({x_expand: true, y_align: Clutter.ActorAlign.CENTER});
        this._countCaption = new St.Label({style_class: 'wallspring-dim'});
        this._countdown = new St.Label({style_class: 'wallspring-countdown'});
        const status = new St.BoxLayout({style_class: 'wallspring-status'});
        this._dot = new St.Widget({style_class: 'wallspring-dot', y_align: Clutter.ActorAlign.CENTER});
        this._statusLabel = new St.Label({style_class: 'wallspring-dim wallspring-status-label',
            y_align: Clutter.ActorAlign.CENTER});
        this._statusLabel.clutter_text.line_wrap = true;
        status.add_child(this._dot);
        status.add_child(this._statusLabel);
        texts.add_child(this._countCaption);
        texts.add_child(this._countdown);
        texts.add_child(status);
        row.add_child(texts);
        const nextBox = new St.BoxLayout({style_class: 'wallspring-next-box'});
        nextBox.add_child(new St.Icon({icon_name: 'view-refresh-symbolic', icon_size: 16}));
        this._nextLabel = new St.Label({text: 'Next', y_align: Clutter.ActorAlign.CENTER});
        nextBox.add_child(this._nextLabel);
        this._nextButton = new St.Button({child: nextBox, style_class: 'button wallspring-next',
            y_align: Clutter.ActorAlign.CENTER, can_focus: true});
        this._nextButton.connect('clicked', () => this._change(() => this._engine.refresh(), false));
        row.add_child(this._nextButton);
        countItem.add_child(row);
        this._main.addMenuItem(countItem);

        // Earlier wallpapers
        this._recentItem = staticItem();
        const recentBox = vbox({x_expand: true, style_class: 'wallspring-recent'});
        recentBox.add_child(new St.Label({text: 'Earlier wallpapers', style_class: 'wallspring-section'}));
        this._thumbs = [];
        for (let r = 0; r < 2; r++) {
            const line = new St.BoxLayout({style_class: 'wallspring-thumb-row', x_expand: true});
            for (let c = 0; c < 3; c++) {
                const b = new St.Button({style_class: 'wallspring-thumb', can_focus: true, x_expand: true});
                b.connect('clicked', () => {
                    if (b._entry)
                        this._change(() => this._engine.applyEntry(b._entry), false);
                });
                line.add_child(b);
                this._thumbs.push(b);
            }
            recentBox.add_child(line);
        }
        this._recentItem.add_child(recentBox);
        this._main.addMenuItem(this._recentItem);

        this._main.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
        this._intervalMenu = this._choiceMenu(this._main, 'Change wallpaper', INTERVALS.map(i => [i[0], i[1]]),
            'interval', key => this._engine.set({interval: key}));
        this._sourceMenu = this._choiceMenu(this._main, 'Source', SOURCE_KEYS.map(k => [k, SOURCES[k].name]),
            'source', key => {
                this._engine.set({source: key});
                const why = SOURCES[key].ready?.(this._engine.cfg, this._engine.secrets);
                if (why) {
                    this._showSettings(true);
                    Main.notify('Wallspring', why);
                }
            });
    }

    /** A submenu of radio choices for one setting. */
    _choiceMenu(section, title, choices, key, onPick) {
        const sub = new PopupMenu.PopupSubMenuMenuItem(title);
        sub._title = title;
        sub._key = key;
        sub._choices = choices;
        sub._items = choices.map(([value, label]) => {
            const it = sub.menu.addAction(label, () => {
                onPick(value);
                this._reload();
            });
            it._value = value;
            return it;
        });
        section.addMenuItem(sub);
        return sub;
    }

    _syncChoice(sub) {
        const value = this._engine.cfg[sub._key];
        const found = sub._choices.find(c => c[0] === value);
        sub.label.text = `${sub._title}: ${found ? found[1] : value || '-'}`;
        for (const it of sub._items)
            it.setOrnament(it._value === value ? PopupMenu.Ornament.DOT : PopupMenu.Ornament.NONE);
    }

    // ---- settings view -------------------------------------------------------------
    // One group per subject; GNOME opens one group at a time, so the popup stays short.
    _buildSettings() {
        const s = this._settings;
        this._entries = [];
        this._radios = [];

        this._fitMenu = this._choiceMenu(s, 'Fit', FITS, 'picture_options', v => {
            this._engine.set({picture_options: v});
            new Gio.Settings({schema_id: 'org.gnome.desktop.background'}).set_string('picture-options', v);
        });
        this._countSwitch = new PopupMenu.PopupSwitchMenuItem('Countdown in top bar', true);
        this._countSwitch.connect('toggled', (_i, on) => {
            this._engine.set({panel_countdown: on});
            this._tick();
        });
        s.addMenuItem(this._countSwitch);

        const unsplash = this._group('Unsplash');
        this._entryRow(unsplash, 'Access Key (your own, free)', 'unsplash_key', {secret: true});
        unsplash.menu.addMenuItem(this._linkItem('Get an Unsplash Access Key', UNSPLASH_KEY_URL));
        this._entryRow(unsplash, 'Search words (used when no theme is set)', 'unsplash_query');
        this._entryRow(unsplash, 'Collection IDs (override the theme)', 'unsplash_collections');
        unsplash.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem('Theme'));
        this._topicSection = new PopupMenu.PopupMenuSection();
        unsplash.menu.addMenuItem(this._topicSection);
        unsplash.menu.connect('open-state-changed', (_m, open) => {
            if (open)
                this._loadTopics();
        });
        this._unsplashGroup = unsplash;

        const wallhaven = this._group('Wallhaven');
        this._entryRow(wallhaven, 'Search words (safe for work only)', 'wallhaven_query');

        const nasa = this._group('NASA picture of the day');
        this._radioItems(nasa.menu, [['random', 'Random from the archive'], ['today', "Today's picture"]], 'nasa_mode');
        this._entryRow(nasa, 'API key (optional, raises the limit)', 'nasa_key', {secret: true});
        nasa.menu.addMenuItem(this._linkItem('Get a free NASA key', NASA_KEY_URL));

        const bing = this._group('Bing photo of the day');
        this._entryRow(bing, 'Region, like en-US, en-GB or ja-JP', 'bing_market');

        const downloads = this._group('Downloads');
        this._entryRow(downloads, 'Download folder', 'download_dir');
        this._entryRow(downloads, 'Keep the newest photos (0 keeps all)', 'keep_files', {number: true});

        const about = staticItem();
        about.add_child(new St.Label({
            text: `Wallspring ${this._ext.metadata['version-name'] ?? ''}. Not affiliated with Unsplash, Microsoft, NASA or Wallhaven.`,
            style_class: 'wallspring-dim wallspring-about', x_expand: true,
        }));
        s.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
        s.addMenuItem(about);
    }

    _group(title) {
        const sub = new PopupMenu.PopupSubMenuMenuItem(title);
        this._settings.addMenuItem(sub);
        return sub;
    }

    /** Radio items for one setting, inside a group. */
    _radioItems(menu, choices, key) {
        for (const [value, label] of choices) {
            const it = menu.addAction(label, () => {
                this._engine.set({[key]: value});
                this._syncSettings();
            });
            it._value = value;
            it._key = key;
            this._radios.push(it);
        }
    }

    _linkItem(label, uri) {
        const it = new PopupMenu.PopupMenuItem(label);
        it.add_style_class_name('wallspring-link');
        it.connect('activate', () => openUri(uri));
        return it;
    }

    _entryRow(group, label, key, {secret = false, number = false} = {}) {
        const item = staticItem();
        const box = vbox({x_expand: true, style_class: 'wallspring-entry-box'});
        box.add_child(new St.Label({text: label, style_class: 'wallspring-dim'}));
        const entry = secret
            ? new St.PasswordEntry({style_class: 'wallspring-entry', x_expand: true, can_focus: true})
            : new St.Entry({style_class: 'wallspring-entry', x_expand: true, can_focus: true});
        box.add_child(entry);
        item.add_child(box);
        const save = () => {
            const text = entry.get_text().trim();
            if (secret) {
                if (text === (this._engine.secrets[key] ?? ''))
                    return;
                if (this._engine.saveSecret(key, text) === 'file')
                    Main.notify('Wallspring', 'GNOME Keyring is not available, so the key was saved to a private file.');
                if (key === 'unsplash_key') {
                    this._topicsLoaded = false;
                    this._loadTopics();
                }
            } else if (number) {
                const n = Math.max(0, parseInt(text, 10) || 0);
                entry.set_text(String(n));
                if (n !== Number(this._engine.cfg[key]))
                    this._engine.set({[key]: n});
            } else if (text !== String(this._engine.cfg[key] ?? '')) {
                this._engine.set({[key]: text});
            }
        };
        entry.clutter_text.connect('activate', save);
        entry.clutter_text.connect('key-focus-out', save);
        this._entries.push({entry, key, secret});
        group.menu.addMenuItem(item);
    }

    _syncSettings() {
        for (const {entry, key, secret} of this._entries)
            entry.set_text(String((secret ? this._engine.secrets[key] : this._engine.cfg[key]) ?? ''));
        this._countSwitch.setToggleState(!!this._engine.cfg.panel_countdown);
        this._syncChoice(this._fitMenu);
        for (const it of this._radios)
            it.setOrnament(this._engine.cfg[it._key] === it._value ? PopupMenu.Ornament.DOT : PopupMenu.Ornament.NONE);
        const topic = this._engine.cfg.unsplash_topic_title;
        this._unsplashGroup.label.text = topic ? `Unsplash: ${topic}` : 'Unsplash';
        if (!this._topicsLoaded) {
            const saved = this._engine.cfg.unsplash_topic
                ? [[this._engine.cfg.unsplash_topic, this._engine.cfg.unsplash_topic_title || 'Saved theme']] : [];
            this._fillTopics([['', 'Any'], ...saved]);
        } else {
            this._fillTopics(this._topics);
        }
    }

    _fillTopics(topics) {
        this._topics = topics;
        this._topicSection.removeAll();
        for (const [id, title] of topics) {
            const it = this._topicSection.addAction(title, () => {
                this._engine.set({unsplash_topic: id, unsplash_topic_title: id ? title : ''});
                this._syncSettings();
            });
            it.setOrnament(id === (this._engine.cfg.unsplash_topic || '') ? PopupMenu.Ornament.DOT : PopupMenu.Ornament.NONE);
        }
    }

    async _loadTopics() {
        if (this._topicsLoaded || !this._engine.secrets.unsplash_key)
            return;
        try {
            const topics = await SOURCES.unsplash.topics(this._engine.net, this._engine.secrets);
            this._topicsLoaded = true;
            this._fillTopics([['', 'Any'], ...topics]);
        } catch (e) {
            Main.notify('Wallspring', `Could not load Unsplash themes: ${e.message}`);
        }
    }

    // ---- state -------------------------------------------------------------------
    _watch() {
        for (const [dir, name] of [[CONFIG_DIR, 'config.json'], [DATA_DIR, 'history.json']]) {
            GLib.mkdir_with_parents(dir, 0o755);
            const mon = Gio.File.new_for_path(dir).monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, null);
            mon.connect('changed', (_m, file, other) => {
                if (file?.get_basename() === name || other?.get_basename() === name)
                    this._queueReload();
            });
            this._monitors.push(mon);
        }
    }

    /**
     * Take the same room in the top bar as the tray icons next to it. Ubuntu's
     * AppIndicator extension drops the icon padding, and in compact mode also the
     * margin and some button padding, so follow its setting when it is installed.
     */
    _matchTrayIcons() {
        const schemaId = 'org.gnome.shell.extensions.appindicator';
        const schema = Gio.SettingsSchemaSource.get_default()?.lookup(schemaId, true);
        const tray = schema?.has_key('compact-mode-enabled') ? new Gio.Settings({schema_id: schemaId}) : null;
        const apply = () => {
            const compact = !!tray?.get_boolean('compact-mode-enabled');
            this._panelIcon.set_style(compact ? 'padding: 0; margin: 0;' : 'padding: 0;');
            this.set_style(compact ? '-natural-hpadding: 10px;' : null);
        };
        if (tray) {
            this._traySettings = tray;
            this._trayChangedId = tray.connect('changed::compact-mode-enabled', apply);
        }
        apply();
    }

    _queueReload() {
        if (this._reloadId || this._engine.busy)
            return;
        this._reloadId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 300, () => {
            this._reloadId = 0;
            this._engine.load();
            this._reload();
            return GLib.SOURCE_REMOVE;
        });
    }

    _reload() {
        const history = this._engine.history;
        const cur = history[0];
        this._empty.visible = !cur;
        this._caption.visible = !!cur;
        if (cur) {
            const ph = cur.photo ?? {};
            this._title.text = ph.title || 'Untitled';
            const src = SOURCES[ph.source];
            this._credit.text = [ph.author ? `Photo by ${ph.author}` : '', src ? `${ph.author ? 'on' : 'from'} ${src.name}` : '']
                .filter(Boolean).join(' ');
            this._setBackground(this._photo, thumbPath(cur.path ?? ''));
        } else {
            this._photo.set_style(null);
        }
        const earlier = history.slice(1).filter(e => e.path && GLib.file_test(e.path, GLib.FileTest.EXISTS)).slice(0, RECENT);
        this._recentItem.visible = earlier.length > 0;
        this._thumbs.forEach((b, i) => {
            const e = earlier[i];
            b._entry = e ?? null;
            b.visible = !!e;
            if (e) {
                this._setBackground(b, thumbPath(e.path));
                b.accessible_name = e.photo?.title || 'Earlier wallpaper';
            }
        });
        this._syncChoice(this._intervalMenu);
        this._syncChoice(this._sourceMenu);
        if (this._inSettings)
            this._syncSettings();
        this._tick();
    }

    _setBackground(actor, thumb) {
        if (GLib.file_test(thumb, GLib.FileTest.EXISTS))
            actor.set_style(`background-image: ${cssUrl(thumb)};`);
        else
            actor.set_style(null);
    }

    _tick() {
        const cfg = this._engine.cfg;
        const due = this._engine.nextChange();
        const now = GLib.get_real_time() / 1e6;
        const off = due === null;
        const busy = this._engine.busy;
        let text;
        if (busy)
            text = 'Changing…';
        else if (off)
            text = 'Off';
        else if (due <= now)
            text = 'Due now';
        else
            text = formatLeft(due - now);

        this._panelLabel.text = text;
        this._panelLabel.visible = !!cfg.panel_countdown && (!off || busy);
        this._countCaption.text = off ? 'Automatic changes' : 'Next wallpaper in';
        this._countdown.text = off && !busy ? 'Paused' : text;

        const iv = INTERVALS.find(i => i[0] === cfg.interval);
        let status;
        if (busy && this._engine.stage) {
            status = this._engine.stage;
        } else if (this._lastError) {
            status = this._lastError;
        } else if (off) {
            status = 'Off. Use Next for a new one';
        } else {
            const when = GLib.DateTime.new_from_unix_local(Math.floor(Math.max(due, now)));
            status = `${iv[1]} · ${when.format(due > now + 86400 ? '%a %H:%M' : 'at %H:%M')}`;
        }
        this._statusLabel.text = status;
        const failed = !!this._lastError && !busy;
        this._dot.visible = !off || failed;
        this._dot.set_style_class_name(`wallspring-dot${failed ? ' error' : ''}`);
        this._nextButton.reactive = !busy;
        this._nextLabel.text = busy ? 'Changing…' : 'Next';

        // Change it right on time. A change missed while logged out happens right after login.
        if (!off && due <= now && !busy && now >= this._retryAt) {
            this._retryAt = now + RETRY_SECONDS;
            this._change(() => this._engine.refresh(), true);
        }
    }

    async _change(work, automatic) {
        if (this._engine.busy)
            return;
        this._engine.busy = true;
        this._engine.stage = '';
        this._tick();
        // A change must always end: after CHANGE_SECONDS stop the downloads, and if
        // something still hangs, stop waiting for it so the popup never stays on "Changing…".
        let soft = 0, hard = 0, timedOut = false;
        const deadline = new Promise((_resolve, reject) => {
            soft = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, CHANGE_SECONDS, () => {
                soft = 0;
                timedOut = true;
                this._engine.net.cancelAll();
                return GLib.SOURCE_REMOVE;
            });
            hard = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, CHANGE_SECONDS + 10, () => {
                hard = 0;
                reject(new Error('stuck'));
                return GLib.SOURCE_REMOVE;
            });
        });
        this._deadlines = () => {
            for (const id of [soft, hard]) {
                if (id)
                    GLib.source_remove(id);
            }
            soft = hard = 0;
        };
        try {
            await Promise.race([work(), deadline]);
            this._lastError = '';
        } catch (e) {
            let msg = e.message || String(e);
            if (timedOut)
                msg = `It took over ${CHANGE_SECONDS / 60} minutes, so it was stopped. Try Next again.`;
            console.warn(`Wallspring: change failed: ${msg}`);
            this._lastError = `Couldn't change it: ${msg}`;
            if (!automatic && !this._destroyed)
                Main.notify('Wallspring', msg);
            this._retryAt = GLib.get_real_time() / 1e6 + RETRY_SECONDS;
        } finally {
            this._deadlines();
            this._deadlines = null;
            this._engine.busy = false;
            this._engine.stage = '';
        }
        if (!this._destroyed) {
            this._engine.load();
            this._reload();
        }
    }

    destroy() {
        this._destroyed = true;
        this._deadlines?.();
        if (this._trayChangedId)
            this._traySettings.disconnect(this._trayChangedId);
        this._trayChangedId = 0;
        for (const id of this._sources)
            GLib.source_remove(id);
        this._sources = [];
        if (this._reloadId)
            GLib.source_remove(this._reloadId);
        this._reloadId = 0;
        for (const m of this._monitors)
            m.cancel();
        this._monitors = [];
        this._engine.destroy();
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
