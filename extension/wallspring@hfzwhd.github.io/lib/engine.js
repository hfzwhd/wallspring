// Everything behind the popup: settings, history, keys, downloads, previews, setting the
// wallpaper, and the schedule. Files are the same ones earlier Wallspring versions used,
// so settings and history carry over:
//   ~/.config/wallspring/config.json        settings
//   ~/.config/wallspring/secrets.json       keys, only when GNOME Keyring is unavailable (mode 600)
//   ~/.local/share/wallspring/history.json  wallpapers that were set, newest first
//   ~/.local/share/wallspring/thumbs/       small previews for the popup

import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GdkPixbuf from 'gi://GdkPixbuf';

import {Net} from './net.js';
import {SOURCES, SourceError, uid} from './sources.js';

Gio._promisify(Gio.File.prototype, 'read_async');

export const APP_ID = 'io.github.hfzwhd.Wallspring';
export const CONFIG_DIR = GLib.build_filenamev([GLib.get_user_config_dir(), 'wallspring']);
export const DATA_DIR = GLib.build_filenamev([GLib.get_user_data_dir(), 'wallspring']);
export const THUMBS_DIR = GLib.build_filenamev([DATA_DIR, 'thumbs']);

export const INTERVALS = [
    ['manual', 'Only when I ask', 0],
    ['hourly', 'Every hour', 3600],
    ['3hours', 'Every 3 hours', 3 * 3600],
    ['daily', 'Every day', 86400],
    ['weekly', 'Every week', 7 * 86400],
];

export const FITS = [
    ['zoom', 'Fill screen'],
    ['scaled', 'Fit inside'],
    ['spanned', 'Span monitors'],
    ['centered', 'Center'],
];

export const DEFAULTS = {
    source: 'bing',
    interval: 'daily',
    download_dir: GLib.build_filenamev([GLib.get_home_dir(), 'Pictures', 'Wallspring']),
    keep_files: 50, // oldest downloads beyond this are deleted (0 = keep all)
    picture_options: 'zoom',
    unsplash_topic: '',
    unsplash_topic_title: '',
    unsplash_query: '',
    unsplash_collections: '',
    bing_market: 'en-US',
    nasa_mode: 'random',
    wallhaven_query: 'nature',
    wallhaven_categories: '100',
    last_change: 0,
    panel_countdown: true,
};

const SECRET_KEYS = ['unsplash_key', 'nasa_key'];
const MAX_HISTORY = 200;
const THUMB_COUNT = 12;
const THUMB_WIDTH = 480;
const FALLBACK_SIZE = [3840, 2160];
const THUMB_SECONDS = 30;    // give up on a preview that takes longer than this

// ---- small file helpers ------------------------------------------------------

function readJson(path, fallback) {
    try {
        const [, bytes] = Gio.File.new_for_path(path).load_contents(null);
        return JSON.parse(new TextDecoder().decode(bytes));
    } catch {
        return fallback;
    }
}

function writeJson(path, value, mode = 0o644) {
    GLib.mkdir_with_parents(GLib.path_get_dirname(path), 0o755);
    const tmp = `${path}.tmp`;
    GLib.file_set_contents(tmp, JSON.stringify(value, null, 1));
    GLib.chmod(tmp, mode);
    Gio.File.new_for_path(tmp).move(Gio.File.new_for_path(path), Gio.FileCopyFlags.OVERWRITE, null, null);
}

export function expandHome(path) {
    return String(path ?? '').replace(/^~(?=\/|$)/, GLib.get_home_dir());
}

const exists = path => !!path && GLib.file_test(path, GLib.FileTest.EXISTS);

export function thumbPath(image) {
    const base = GLib.path_get_basename(image);
    const dot = base.lastIndexOf('.');
    return GLib.build_filenamev([THUMBS_DIR, `${dot > 0 ? base.slice(0, dot) : base}.jpg`]);
}

function fileName(p) {
    const safe = String(p.id).replace(/[^A-Za-z0-9_.-]+/g, '_').slice(0, 80);
    const ext = p.image_url.toLowerCase().split('?')[0].endsWith('.png') ? '.png' : '.jpg';
    return `${p.source}-${safe}${ext}`;
}

// ---- schedule ----------------------------------------------------------------

/** When the next automatic change is due (epoch seconds), or null when off.
 *  "Every day" means once per calendar day (just after local midnight); "every week"
 *  likewise seven days on. Hourly intervals count from the last change. */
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

// ---- keys (GNOME Keyring when available) ---------------------------------------

let Secret = null;
try {
    Secret = (await import('gi://Secret')).default;
} catch {
    Secret = null;
}

function secretSchema() {
    return new Secret.Schema({
        name: APP_ID, flags: Secret.SchemaFlags.NONE,
        attributes: {key: Secret.SchemaAttributeType.STRING},
    });
}

// ---- the engine ------------------------------------------------------------------

export class Engine {
    constructor() {
        this.net = new Net();
        this.cfg = {...DEFAULTS};
        this.history = [];
        this.secrets = {};
        this.busy = false;
        this.stage = '';
        this.load();
        this._loadSecrets();
    }

    destroy() {
        this.net.destroy();
    }

    load() {
        this.cfg = {...DEFAULTS, ...readJson(`${CONFIG_DIR}/config.json`, {})};
        const h = readJson(`${DATA_DIR}/history.json`, []);
        this.history = Array.isArray(h) ? h : [];
    }

    set(changes) {
        const saved = {...readJson(`${CONFIG_DIR}/config.json`, {}), ...changes};
        writeJson(`${CONFIG_DIR}/config.json`, saved);
        this.cfg = {...DEFAULTS, ...saved};
    }

    // keys
    _loadSecrets() {
        const out = {};
        const file = readJson(`${CONFIG_DIR}/secrets.json`, {});
        for (const k of SECRET_KEYS) {
            let v = null;
            if (Secret) {
                try {
                    v = Secret.password_lookup_sync(secretSchema(), {key: k}, null);
                } catch {}
            }
            out[k] = v || file[k] || '';
        }
        this.secrets = out;
    }

    /** Store a key. Returns 'keyring' or 'file'. */
    saveSecret(name, value) {
        value = value.trim();
        this.secrets[name] = value;
        if (Secret) {
            try {
                if (value)
                    Secret.password_store_sync(secretSchema(), {key: name}, Secret.COLLECTION_DEFAULT, `Wallspring ${name}`, value, null);
                else
                    Secret.password_clear_sync(secretSchema(), {key: name}, null);
                this._writeFileSecret(name, '');
                return 'keyring';
            } catch {}
        }
        this._writeFileSecret(name, value);
        return 'file';
    }

    _writeFileSecret(name, value) {
        const path = `${CONFIG_DIR}/secrets.json`;
        const data = readJson(path, {});
        if (value)
            data[name] = value;
        else if (name in data)
            delete data[name];
        else
            return;
        writeJson(path, data, 0o600);
    }

    // schedule
    nextChange() {
        return nextChange(this.cfg);
    }

    screenSize() {
        let w = 0, h = 0;
        const n = global.display.get_n_monitors();
        for (let i = 0; i < n; i++) {
            const g = global.display.get_monitor_geometry(i);
            const s = global.display.get_monitor_scale(i);
            w = Math.max(w, Math.round(g.width * s));
            h = Math.max(h, Math.round(g.height * s));
        }
        return w && h ? [w, h] : FALLBACK_SIZE;
    }

    // changing the wallpaper
    async refresh() {
        const src = SOURCES[this.cfg.source] ?? SOURCES.bing;
        const exclude = new Set(this.history.map(e => uid(e.photo ?? {})));
        const [w, h] = this.screenSize();
        this.stage = `Asking ${src.name}…`;
        const p = await src.fetch(this.net, this.cfg, this.secrets, w, h, exclude);
        const folder = expandHome(this.cfg.download_dir);
        const dest = GLib.build_filenamev([folder, fileName(p)]);
        if (!exists(dest)) {
            this.stage = 'Downloading the photo…';
            await this.net.download(p.image_url, dest);
        }
        this._apply(dest);
        this.stage = 'Making the preview…';
        try {
            await src.onUsed?.(this.net, p, this.secrets);
        } catch (e) {
            console.warn(`Wallspring: ${src.name} did not record the download: ${e.message}`);
        }
        this.history = [{photo: p, path: dest, set_at: Math.floor(Date.now() / 1000)},
            ...this.history.filter(e => uid(e.photo ?? {}) !== uid(p))].slice(0, MAX_HISTORY);
        this._saveHistory();
        this._markChanged();
        this._prune(folder);
        await this.updateThumbs();
    }

    async applyEntry(entry) {
        const path = entry.path || GLib.build_filenamev([expandHome(this.cfg.download_dir), fileName(entry.photo)]);
        if (!exists(path)) {
            this.stage = 'Downloading the photo…';
            try {
                await this.net.download(entry.photo.image_url, path);
            } catch (e) {
                throw new SourceError(`The saved file is gone and could not be downloaded again: ${e.message}`);
            }
        }
        this._apply(path);
        this.history = [{...entry, path, set_at: Math.floor(Date.now() / 1000)},
            ...this.history.filter(e => e.path !== path)];
        this._saveHistory();
        this._markChanged();
        await this.updateThumbs();
    }

    _apply(path) {
        const uri = Gio.File.new_for_path(path).get_uri();
        const bg = new Gio.Settings({schema_id: 'org.gnome.desktop.background'});
        bg.set_string('picture-uri', uri);
        if (bg.settings_schema.has_key('picture-uri-dark'))
            bg.set_string('picture-uri-dark', uri);
        bg.set_string('picture-options', this.cfg.picture_options || 'zoom');
    }

    _saveHistory() {
        writeJson(`${DATA_DIR}/history.json`, this.history);
    }

    _markChanged() {
        this.set({last_change: Math.floor(Date.now() / 1000)});
    }

    _prune(folder) {
        const keep = Number(this.cfg.keep_files) || 0;
        if (keep <= 0)
            return;
        const protect = new Set(this.history.slice(0, 10).map(e => e.path));
        const files = [];
        try {
            const en = Gio.File.new_for_path(folder).enumerate_children('standard::name,standard::type,time::modified',
                Gio.FileQueryInfoFlags.NONE, null);
            let info;
            while ((info = en.next_file(null))) {
                if (info.get_file_type() === Gio.FileType.REGULAR && !info.get_name().startsWith('.'))
                    files.push([info.get_attribute_uint64('time::modified'), GLib.build_filenamev([folder, info.get_name()])]);
            }
        } catch {
            return;
        }
        files.sort((a, b) => b[0] - a[0]);
        for (const [, path] of files.slice(keep)) {
            if (!protect.has(path)) {
                try {
                    Gio.File.new_for_path(path).delete(null);
                } catch {}
            }
        }
    }

    // previews
    async updateThumbs() {
        const recent = this.history.slice(0, THUMB_COUNT).map(e => e.path).filter(Boolean);
        for (const path of recent) {
            if (!exists(thumbPath(path)) && exists(path)) {
                try {
                    await this._makeThumb(path, thumbPath(path));
                } catch (e) {
                    console.warn(`Wallspring: no preview for ${path}: ${e.message}`);
                }
            }
        }
        const wanted = new Set(recent.map(p => GLib.path_get_basename(thumbPath(p))));
        try {
            const en = Gio.File.new_for_path(THUMBS_DIR).enumerate_children('standard::name', Gio.FileQueryInfoFlags.NONE, null);
            let info;
            while ((info = en.next_file(null))) {
                if (info.get_name().endsWith('.jpg') && !wanted.has(info.get_name()))
                    Gio.File.new_for_path(`${THUMBS_DIR}/${info.get_name()}`).delete(null);
            }
        } catch {}
    }

    async _makeThumb(image, out) {
        GLib.mkdir_with_parents(THUMBS_DIR, 0o755);
        const input = await Gio.File.new_for_path(image).read_async(GLib.PRIORITY_LOW, null);
        // Decoding a 4K photo takes a moment, so do it off the main loop,
        // and never wait on it forever: a stuck image loader must not stall a change.
        const cancel = new Gio.Cancellable();
        let timer = 0;
        let pb;
        try {
            pb = await new Promise((resolve, reject) => {
                timer = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, THUMB_SECONDS, () => {
                    timer = 0;
                    cancel.cancel();
                    reject(new Error('the image took too long to load'));
                    return GLib.SOURCE_REMOVE;
                });
                GdkPixbuf.Pixbuf.new_from_stream_at_scale_async(input, THUMB_WIDTH, -1, true, cancel, (_s, res) => {
                    try {
                        resolve(GdkPixbuf.Pixbuf.new_from_stream_finish(res));
                    } catch (e) {
                        reject(e);
                    }
                });
            });
        } finally {
            if (timer)
                GLib.source_remove(timer);
            input.close(null);
        }
        pb.savev(`${out}.tmp`, 'jpeg', ['quality'], ['85']);
        Gio.File.new_for_path(`${out}.tmp`).move(Gio.File.new_for_path(out), Gio.FileCopyFlags.OVERWRITE, null, null);
    }
}
