// HTTP helpers on libsoup 3, which GNOME Shell already uses.

import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Soup from 'gi://Soup?version=3.0';

Gio._promisify(Soup.Session.prototype, 'send_and_read_async');
Gio._promisify(Soup.Session.prototype, 'send_async');
Gio._promisify(Gio.File.prototype, 'replace_async');
Gio._promisify(Gio.OutputStream.prototype, 'splice_async');

export const USER_AGENT = 'Wallspring (+https://github.com/hfzwhd/wallspring)';

/** A failed request, with a message fit to show the user. */
export class NetworkError extends Error {
    constructor(message, status = 0) {
        super(message);
        this.status = status;
    }
}

export function withParams(url, params) {
    if (!params)
        return url;
    const q = Object.entries(params)
        .filter(([, v]) => v !== null && v !== undefined && v !== '')
        .map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(String(v))}`)
        .join('&');
    return q ? `${url}${url.includes('?') ? '&' : '?'}${q}` : url;
}

function hostOf(url) {
    try {
        return GLib.Uri.parse(url, GLib.UriFlags.NONE).get_host() ?? url;
    } catch {
        return url;
    }
}

export class Net {
    constructor() {
        this._session = new Soup.Session({user_agent: USER_AGENT, timeout: 30});
        this._cancellable = new Gio.Cancellable();
    }

    destroy() {
        this._cancellable.cancel();
        this._session.abort();
    }

    /** Stop every request in flight. Later requests work as usual. */
    cancelAll() {
        this._cancellable.cancel();
        this._cancellable = new Gio.Cancellable();
    }

    _message(url, headers) {
        let msg;
        try {
            msg = Soup.Message.new('GET', url);
        } catch {
            msg = null;
        }
        if (!msg)
            throw new NetworkError(`Not a valid address: ${url}`);
        for (const [k, v] of Object.entries(headers ?? {}))
            msg.get_request_headers().replace(k, v);
        return msg;
    }

    async _read(url, headers) {
        const msg = this._message(url, headers);
        let bytes;
        try {
            bytes = await this._session.send_and_read_async(msg, GLib.PRIORITY_DEFAULT, this._cancellable);
        } catch (e) {
            throw new NetworkError(`Could not reach ${hostOf(url)}: ${e.message}`);
        }
        const text = new TextDecoder().decode(bytes.toArray());
        const status = msg.get_status();
        if (status < 200 || status >= 300)
            throw new NetworkError(`${hostOf(url)} answered ${status}: ${text.slice(0, 200) || msg.get_reason_phrase()}`, status);
        return text;
    }

    async getJson(url, params = null, headers = null) {
        const full = withParams(url, params);
        const text = await this._read(full, headers);
        try {
            return JSON.parse(text);
        } catch {
            throw new NetworkError(`${hostOf(full)} sent something that is not JSON`);
        }
    }

    getText(url, headers = null) {
        return this._read(url, headers);
    }

    /** Download url to path, through a temporary file so a failed download leaves nothing. */
    async download(url, path, headers = null) {
        const msg = this._message(url, headers);
        const dir = GLib.path_get_dirname(path);
        GLib.mkdir_with_parents(dir, 0o755);
        const tmp = Gio.File.new_for_path(`${dir}/.part-${GLib.path_get_basename(path)}`);
        try {
            const input = await this._session.send_async(msg, GLib.PRIORITY_DEFAULT, this._cancellable);
            const status = msg.get_status();
            if (status < 200 || status >= 300)
                throw new NetworkError(`${hostOf(url)} answered ${status}`, status);
            const out = await tmp.replace_async(null, false, Gio.FileCreateFlags.NONE,
                GLib.PRIORITY_DEFAULT, this._cancellable);
            await out.splice_async(input,
                Gio.OutputStreamSpliceFlags.CLOSE_SOURCE | Gio.OutputStreamSpliceFlags.CLOSE_TARGET,
                GLib.PRIORITY_DEFAULT, this._cancellable);
            tmp.move(Gio.File.new_for_path(path), Gio.FileCopyFlags.OVERWRITE, null, null);
        } catch (e) {
            try {
                tmp.delete(null);
            } catch {}
            if (e instanceof NetworkError)
                throw e;
            throw new NetworkError(`Download failed: ${e.message}`);
        }
        return path;
    }
}
