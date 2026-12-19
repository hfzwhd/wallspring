// Photo sources. Each fetch(net, cfg, secrets, width, height, exclude) returns a photo:
// {source, id, image_url, page_url, title, author, author_url, location, download_location}.
// `net` only needs getJson(url, params, headers) and getText(url), so tests can fake it.

export class SourceError extends Error {}

export const UTM_SOURCE = 'wallspring';

export function photo(fields) {
    return {
        source: '', id: '', image_url: '', page_url: '', title: '', author: '', author_url: '',
        location: '', download_location: '', extra: {}, ...fields,
    };
}

export const uid = p => `${p.source}-${p.id}`;

const pickRandom = list => list[Math.floor(Math.random() * list.length)];

export function unescapeHtml(s) {
    const named = {amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", nbsp: ' '};
    return s.replace(/&(#x[0-9a-f]+|#\d+|[a-z]+);/gi, (m, code) => {
        if (code[0] === '#') {
            const n = code[1].toLowerCase() === 'x' ? parseInt(code.slice(2), 16) : parseInt(code.slice(1), 10);
            return Number.isFinite(n) ? String.fromCodePoint(n) : m;
        }
        return named[code.toLowerCase()] ?? m;
    });
}

// ---- Bing ------------------------------------------------------------------

const BING_ARCHIVE = 'https://www.bing.com/HPImageArchive.aspx';

function bingId(img) {
    const m = /OHR\.([^_]+_[^_]+)/.exec(img.urlbase ?? '');
    return m ? m[1] : img.startdate || img.hsh || '';
}

export function bingPhoto(img) {
    const copyright = img.copyright ?? '';
    let title = img.title ?? '', author = '', location = '';
    const m = /^(.*?)\s*\((?:©|&copy;)\s*(.+)\)\s*$/.exec(copyright);
    if (m) {
        title ||= m[1];
        author = m[2];
        location = m[1];
    }
    return photo({
        source: 'bing', id: bingId(img), image_url: `https://www.bing.com${img.urlbase}_UHD.jpg`,
        page_url: img.copyrightlink ?? '', title, author, location: location !== title ? location : '',
    });
}

const bing = {
    key: 'bing',
    name: 'Bing photo of the day',
    async fetch(net, cfg, _secrets, _w, _h, exclude) {
        let data;
        try {
            data = await net.getJson(BING_ARCHIVE, {format: 'js', idx: 0, n: 8, mkt: cfg.bing_market || 'en-US'});
        } catch (e) {
            throw new SourceError(e.message);
        }
        const images = data?.images ?? [];
        if (!images.length)
            throw new SourceError('Bing returned no images.');
        const fresh = images.filter(i => !exclude.has(`bing-${bingId(i)}`));
        // Today's photo first; otherwise a random recent one.
        const img = fresh.length && fresh[0] === images[0] ? fresh[0] : pickRandom(fresh.length ? fresh : images);
        return bingPhoto(img);
    },
};

// ---- Wallhaven -------------------------------------------------------------

const wallhaven = {
    key: 'wallhaven',
    name: 'Wallhaven',
    async fetch(net, cfg, _secrets, width, height, exclude) {
        const query = (cfg.wallhaven_query ?? '').trim();
        let data;
        try {
            data = await net.getJson('https://wallhaven.cc/api/v1/search', {
                q: query, categories: cfg.wallhaven_categories || '100',
                purity: '100', // safe for work only, always
                sorting: 'random', atleast: `${width}x${height}`, ratios: 'landscape',
            });
        } catch (e) {
            throw new SourceError(e.message);
        }
        const items = data?.data ?? [];
        if (!items.length)
            throw new SourceError('No Wallhaven wallpapers match this search.');
        const pick = items.find(i => !exclude.has(`wallhaven-${i.id}`)) ?? items[0];
        const title = query ? query.replace(/\b\w/g, c => c.toUpperCase()) : `Wallhaven ${pick.id}`;
        return photo({
            source: 'wallhaven', id: pick.id, image_url: pick.path, page_url: pick.url ?? '', title,
            extra: {resolution: pick.resolution ?? ''},
        });
    },
};

// ---- Unsplash --------------------------------------------------------------
// Follows https://help.unsplash.com/api-guidelines/unsplash-api-guidelines: images come
// from photo.urls, download_location is called when a photo is used, and the
// photographer and Unsplash are credited with utm links.

const UNSPLASH_API = 'https://api.unsplash.com';

export function utm(url) {
    if (!url)
        return url;
    const [base, hash] = url.split('#');
    const sep = base.includes('?') ? '&' : '?';
    return `${base}${sep}utm_source=${UTM_SOURCE}&utm_medium=referral${hash !== undefined ? `#${hash}` : ''}`;
}

export function sized(raw, width, height) {
    const sep = raw.includes('?') ? '&' : '?';
    return `${raw}${sep}w=${width}&h=${height}&fit=crop&crop=entropy&fm=jpg&q=85`;
}

function unsplashHeaders(secrets) {
    return {'Authorization': `Client-ID ${secrets.unsplash_key ?? ''}`, 'Accept-Version': 'v1'};
}

export function unsplashPhoto(p, width, height) {
    const user = p.user ?? {};
    return photo({
        source: 'unsplash', id: p.id, image_url: sized(p.urls.raw, width, height),
        page_url: utm(p.links?.html ?? ''), title: p.description || p.alt_description || '',
        author: user.name ?? '', author_url: utm(user.links?.html ?? ''),
        location: p.location?.name ?? '', download_location: p.links?.download_location ?? '',
    });
}

const unsplash = {
    key: 'unsplash',
    name: 'Unsplash',
    needsKey: true,
    ready(_cfg, secrets) {
        return secrets.unsplash_key ? '' : 'Add your Unsplash Access Key in Settings to use Unsplash.';
    },
    async topics(net, secrets) {
        const data = await net.getJson(`${UNSPLASH_API}/topics`, {per_page: 30, order_by: 'featured'},
            unsplashHeaders(secrets));
        return data.map(t => [t.id, t.title]);
    },
    async fetch(net, cfg, secrets, width, height, exclude) {
        const why = this.ready(cfg, secrets);
        if (why)
            throw new SourceError(why);
        const params = {orientation: 'landscape', content_filter: 'high', count: 5};
        const query = (cfg.unsplash_query ?? '').trim();
        const collections = (cfg.unsplash_collections ?? '').trim();
        const topic = (cfg.unsplash_topic ?? '').trim();
        // The API ignores the query when collections or topics are set, so pick one.
        if (collections)
            params.collections = collections.replace(/\s+/g, '');
        else if (topic)
            params.topics = topic;
        else if (query)
            params.query = query;
        let data;
        try {
            data = await net.getJson(`${UNSPLASH_API}/photos/random`, params, unsplashHeaders(secrets));
        } catch (e) {
            if (e.status === 401)
                throw new SourceError('Unsplash rejected the Access Key. Check it in Settings.');
            if (e.status === 403)
                throw new SourceError('Unsplash hourly request limit reached. Try again later.');
            if (e.status === 404)
                throw new SourceError('No Unsplash photos match this theme or collection.');
            throw new SourceError(e.message);
        }
        const list = Array.isArray(data) ? data : [data];
        if (!list.length)
            throw new SourceError('Unsplash returned no photos.');
        const pick = list.find(p => !exclude.has(`unsplash-${p.id}`)) ?? list[0];
        return unsplashPhoto(pick, width, height);
    },
    async onUsed(net, p, secrets) {
        if (p.download_location && secrets.unsplash_key) {
            try {
                await net.getJson(p.download_location, null, unsplashHeaders(secrets));
            } catch {} // tracking must not break the wallpaper change
        }
    },
};

// ---- NASA APOD -------------------------------------------------------------
// Tries the APOD API, then APOD's home on science.nasa.gov, then the classic
// apod.nasa.gov pages; the API has been unreliable since APOD moved.

const NASA_API = 'https://api.nasa.gov/planetary/apod';
const APOD_SITE = 'https://apod.nasa.gov/apod/';
const SCIENCE_TODAY = 'https://science.nasa.gov/apod/';
const SCIENCE_RANDOM = 'https://science.nasa.gov/apod/random-apod/';
const MONTHS = ['january', 'february', 'march', 'april', 'may', 'june', 'july', 'august',
    'september', 'october', 'november', 'december'];
const SCIENCE_IMG = 'https://assets\\.science\\.nasa\\.gov/dynamicimage/assets/science/cds/apod/apod/' +
    '(\\d{4})/([a-z]+)/([^"\'?\\s<>]+\\.(?:jpe?g|png))';
const SCIENCE_ARTICLE = 'https://science\\.nasa\\.gov/image-article/apod-(\\d{4})-([a-z]+)-(\\d{1,2})-([a-z0-9-]+)/';
const FIRST_DAY = Date.UTC(1995, 5, 20);
const BUSY = "NASA's picture site is not responding right now. Try again later.";

export const apodPageUrl = date => `${APOD_SITE}ap${date.slice(2).replaceAll('-', '')}.html`;

const isoDay = ms => new Date(ms).toISOString().slice(0, 10);

function localToday() {
    const d = new Date();
    return Date.UTC(d.getFullYear(), d.getMonth(), d.getDate());
}

/** Read a classic apYYMMDD.html page. Returns null when that day is not a picture. */
export function parseApodPage(page, date) {
    const m = /<a\s+href="(image\/[^"]+\.(?:jpe?g|png|gif))"/i.exec(page);
    if (!m)
        return null;
    let title = '';
    const t = /<title>([\s\S]*?)<\/title>/i.exec(page);
    if (t) {
        const parts = unescapeHtml(t[1]).split(' - ');
        title = (parts.length > 1 ? parts.slice(1).join(' - ') : parts[0]).trim();
    }
    let author = 'NASA';
    const c = /Credit([\s\S]*?)<\/center>/i.exec(page);
    if (c) {
        let text = unescapeHtml(c[1].replace(/<[^>]+>/g, ' '));
        text = text.split(/\s+/).join(' ').trim().replace(/^[^:]*:\s*/, '');
        if (text)
            author = text.slice(0, 120);
    }
    return photo({source: 'nasa', id: date, image_url: APOD_SITE + m[1], page_url: apodPageUrl(date), title, author});
}

function scienceDate(year, month, day) {
    const m = MONTHS.indexOf(month.toLowerCase()) + 1;
    return m ? `${year}-${String(m).padStart(2, '0')}-${String(Number(day)).padStart(2, '0')}` : '';
}

const slugTitle = s => {
    const t = s.replaceAll('-', ' ').trim();
    return t.charAt(0).toUpperCase() + t.slice(1);
};

/** APOD pictures linked from a science.nasa.gov page, in page order (the <head> is skipped). */
export function scienceEntries(page) {
    const start = page.indexOf('</head>');
    const body = start >= 0 ? page.slice(start) : page;
    const arts = [...body.matchAll(new RegExp(SCIENCE_ARTICLE, 'gi'))];
    const out = [], seen = new Set();
    arts.forEach((art, i) => {
        const end = art.index + art[0].length;
        const stop = Math.min(i + 1 < arts.length ? arts[i + 1].index : body.length, end + 2000);
        const img = new RegExp(SCIENCE_IMG, 'i').exec(body.slice(end, stop));
        if (!img)
            return;
        const date = scienceDate(art[1], art[2], art[3]);
        if (!date || seen.has(date))
            return;
        seen.add(date);
        out.push(photo({source: 'nasa', id: date, image_url: img[0], page_url: art[0],
            title: slugTitle(art[4]), author: 'NASA APOD'}));
    });
    return out;
}

export function parseSciencePage(page, newest = false) {
    const entries = scienceEntries(page);
    if (!entries.length)
        return null;
    return newest ? entries.reduce((a, b) => (b.id > a.id ? b : a)) : entries[0];
}

/** [date, url, title] of APOD article links on a page, newest first. */
export function articleLinks(page) {
    const out = new Map();
    for (const art of page.matchAll(new RegExp(SCIENCE_ARTICLE, 'gi'))) {
        const date = scienceDate(art[1], art[2], art[3]);
        if (date && !out.has(date))
            out.set(date, [date, art[0], slugTitle(art[4])]);
    }
    return [...out.values()].sort((a, b) => (a[0] < b[0] ? 1 : -1));
}

/** Read an image-article page; its og:image is the APOD picture itself. */
export function parseArticle(page, date, url, title) {
    const end = page.indexOf('</head>');
    const head = end >= 0 ? page.slice(0, end) : page;
    const year = date.slice(0, 4), month = MONTHS[Number(date.slice(5, 7)) - 1];
    for (const img of head.matchAll(new RegExp(SCIENCE_IMG, 'gi'))) {
        // A video APOD falls back to a site-wide image from another month; skip it.
        if (img[1] === year && img[2].toLowerCase() === month) {
            const t = /<meta property="og:title" content="([^"]+)"/.exec(head);
            if (t) {
                const clean = unescapeHtml(t[1]).replace(' - NASA Science', '')
                    .replace(/^APOD:\s*\d{4}\s+\w+\s+\d{1,2}\s*-\s*/, '').trim();
                title = clean || title;
            }
            return photo({source: 'nasa', id: date, image_url: img[0], page_url: url, title, author: 'NASA APOD'});
        }
    }
    return null;
}

const nasa = {
    key: 'nasa',
    name: 'NASA picture of the day',
    async fetch(net, cfg, secrets, _w, _h, exclude) {
        const mode = cfg.nasa_mode || 'random';
        const errors = [];
        for (const attempt of [this._fromApi, this._fromScience, this._fromSite]) {
            try {
                return await attempt.call(this, net, mode, exclude, secrets);
            } catch (e) {
                errors.push(e);
            }
        }
        // Prefer a specific message (rate limit, video) over the generic one.
        throw errors.find(e => !e.message.includes('not responding')) ?? errors[0];
    },

    async _fromApi(net, mode, exclude, secrets) {
        const params = {api_key: secrets.nasa_key || 'DEMO_KEY', thumbs: 'false'};
        if (mode === 'random')
            params.count = 10;
        let data;
        try {
            data = await net.getJson(NASA_API, params);
        } catch (e) {
            if (e.status === 429)
                throw new SourceError("NASA's request limit was reached. Add your own free key in Settings.");
            throw new SourceError("NASA's picture service is not responding right now. Try again later.");
        }
        const items = Array.isArray(data) ? data : [data];
        const images = items.filter(i => i.media_type === 'image' && (i.hdurl || i.url));
        if (!images.length)
            throw new SourceError("Today's NASA picture is a video. Try random mode or another source.");
        const pick = images.find(i => !exclude.has(`nasa-${i.date}`)) ?? images[0];
        return photo({
            source: 'nasa', id: pick.date, image_url: pick.hdurl || pick.url, page_url: apodPageUrl(pick.date),
            title: pick.title ?? '', author: (pick.copyright || 'NASA').trim().replaceAll('\n', ' '),
        });
    },

    async _fromScience(net, mode, exclude) {
        if (mode !== 'random') {
            let links;
            try {
                links = articleLinks(await net.getText(SCIENCE_TODAY));
            } catch {
                throw new SourceError(BUSY);
            }
            for (const [date, url, title] of links.slice(0, 3)) {
                try {
                    const p = parseArticle(await net.getText(url), date, url, title);
                    if (p)
                        return p;
                } catch {}
            }
            throw new SourceError(BUSY);
        }
        let found = null;
        for (let i = 0; i < 3; i++) {
            let p;
            try {
                p = parseSciencePage(await net.getText(SCIENCE_RANDOM));
            } catch {
                break;
            }
            if (p && !exclude.has(uid(p)))
                return p;
            found ??= p;
        }
        if (found)
            return found;
        throw new SourceError(BUSY);
    },

    async _fromSite(net, mode, exclude) {
        const today = localToday();
        const days = mode === 'random'
            ? Array.from({length: 6}, () => FIRST_DAY + Math.floor(Math.random() * ((today - FIRST_DAY) / 86400000 + 1)) * 86400000)
            : [today, today - 86400000]; // today's page may not be up yet
        let found = null;
        for (const day of days) {
            const date = isoDay(day);
            let p;
            try {
                p = parseApodPage(await net.getText(apodPageUrl(date)), date);
            } catch {
                continue;
            }
            if (p) {
                if (!exclude.has(uid(p)))
                    return p;
                found ??= p;
            }
        }
        if (found)
            return found;
        throw new SourceError(BUSY);
    },
};

export const SOURCES = {bing, unsplash, nasa, wallhaven};
export const SOURCE_KEYS = ['bing', 'unsplash', 'nasa', 'wallhaven'];
