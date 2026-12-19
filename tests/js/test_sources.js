// Run with: gjs -m tests/js/test_sources.js
import System from 'system';
import {SOURCES, SourceError, articleLinks, bingPhoto, parseApodPage, parseArticle, parseSciencePage,
    sized, unescapeHtml, utm} from '../../extension/wallspring@hfzwhd.github.io/lib/sources.js';
import {ARTICLE, PAGE, SCIENCE, TODAY, VIDEO, VIDEO_ARTICLE} from './fixtures.js';

let failed = 0, passed = 0;
const tests = [];
const test = (name, fn) => tests.push([name, fn]);
function eq(a, b, what = '') {
    if (JSON.stringify(a) !== JSON.stringify(b))
        throw new Error(`${what} expected ${JSON.stringify(b)}, got ${JSON.stringify(a)}`);
}
function ok(v, what = '') {
    if (!v)
        throw new Error(`expected true: ${what}`);
}

class FakeNet {
    constructor({json = [], text = []} = {}) {
        this.json = json;
        this.text = text;
        this.calls = [];
    }

    async getJson(url, params, headers) {
        this.calls.push({url, params, headers});
        const r = this.json.shift();
        if (r instanceof Error)
            throw r;
        return r;
    }

    async getText(url) {
        this.calls.push({url});
        const r = this.text.shift();
        if (r === undefined || r instanceof Error)
            throw r ?? new Error('no more pages');
        return r;
    }
}

const httpError = status => Object.assign(new Error(`x answered ${status}`), {status});

test('html entities', () => eq(unescapeHtml('A &amp; B &#169; &#x41;'), 'A & B © A'));

test('NASA classic page', () => {
    const p = parseApodPage(PAGE, '2026-12-09');
    eq(p.image_url, 'https://apod.nasa.gov/apod/image/2612/horsehead_big.jpg');
    eq(p.title, 'The Horsehead & Flame');
    eq(p.author, 'Jane Astro');
    eq(p.page_url, 'https://apod.nasa.gov/apod/ap261209.html');
    eq(parseApodPage(VIDEO, '2026-12-09'), null);
});

test('NASA science page', () => {
    const p = parseSciencePage(SCIENCE);
    eq(p.image_url, 'https://assets.science.nasa.gov/dynamicimage/assets/science/cds/apod/apod/2018/december/EverestStarTrailsJeffDai.jpg');
    eq(p.id, '2018-12-01');
    eq(p.title, 'Mount everest star trails');
    eq(articleLinks(TODAY).map(l => l[0]), ['2026-12-08', '2026-04-19']);
});

test('NASA article', () => {
    const p = parseArticle(ARTICLE, '2026-12-08', 'u', 'slug title');
    eq(p.title, 'Carina Nebula Complex from Roman Space Telescope');
    ok(p.image_url.endsWith('/2026/december/Carina_Roman_2000.jpg'));
    eq(parseArticle(VIDEO_ARTICLE, '2026-12-09', 'u', 't'), null);
});

test('NASA falls back to the site when the API is down', async () => {
    const net = new FakeNet({json: [httpError(503)], text: [TODAY, ARTICLE]});
    const p = await SOURCES.nasa.fetch(net, {nasa_mode: 'today'}, {}, 1, 1, new Set());
    eq(p.id, '2026-12-08');
});

test('NASA friendly error when everything is down', async () => {
    const net = new FakeNet({json: [httpError(429)]});
    try {
        await SOURCES.nasa.fetch(net, {nasa_mode: 'today'}, {}, 1, 1, new Set());
        throw new Error('no error');
    } catch (e) {
        ok(e instanceof SourceError);
        ok(e.message.includes('request limit'), e.message);
    }
});

test('Bing maps fields and prefers today', async () => {
    const img = {urlbase: '/th?id=OHR.Kyoto_EN-US123', copyright: 'Kyoto, Japan (© Jane Doe/Getty)',
        title: 'Golden hour', copyrightlink: 'https://bing.com/x'};
    const p = bingPhoto(img);
    eq(p.id, 'Kyoto_EN-US123');
    eq(p.author, 'Jane Doe/Getty');
    eq(p.location, 'Kyoto, Japan');
    eq(p.image_url, 'https://www.bing.com/th?id=OHR.Kyoto_EN-US123_UHD.jpg');
    const net = new FakeNet({json: [{images: [img, {...img, urlbase: '/th?id=OHR.Old_EN-US1'}]}]});
    eq((await SOURCES.bing.fetch(net, {}, {}, 1, 1, new Set())).id, 'Kyoto_EN-US123');
    eq(net.calls[0].params.mkt, 'en-US');
});

test('Wallhaven is always safe for work and sized', async () => {
    const net = new FakeNet({json: [{data: [{id: 'a1', path: 'https://w/a1.jpg', url: 'https://w/a1'}]}]});
    const p = await SOURCES.wallhaven.fetch(net, {wallhaven_query: 'misty forest'}, {}, 2560, 1440, new Set());
    eq(net.calls[0].params.purity, '100');
    eq(net.calls[0].params.atleast, '2560x1440');
    eq(p.title, 'Misty Forest');
});

test('Unsplash needs a key, credits and tracks downloads', async () => {
    try {
        await SOURCES.unsplash.fetch(new FakeNet(), {}, {}, 1, 1, new Set());
        throw new Error('no error');
    } catch (e) {
        ok(e.message.includes('Access Key'), e.message);
    }
    const api = {id: 'u1', description: 'Hills', urls: {raw: 'https://images.unsplash.com/p?ixid=1'},
        links: {html: 'https://unsplash.com/photos/u1', download_location: 'https://api.unsplash.com/photos/u1/download'},
        user: {name: 'Ana', links: {html: 'https://unsplash.com/@ana'}}};
    const net = new FakeNet({json: [[api], {}]});
    const p = await SOURCES.unsplash.fetch(net, {unsplash_collections: '1, 2', unsplash_query: 'x'},
        {unsplash_key: 'K'}, 100, 50, new Set());
    eq(net.calls[0].params.collections, '1,2');
    eq(net.calls[0].params.query, undefined);
    eq(net.calls[0].headers.Authorization, 'Client-ID K');
    eq(p.image_url, sized(api.urls.raw, 100, 50));
    eq(p.author_url, 'https://unsplash.com/@ana?utm_source=wallspring&utm_medium=referral');
    await SOURCES.unsplash.onUsed(net, p, {unsplash_key: 'K'});
    eq(net.calls[1].url, 'https://api.unsplash.com/photos/u1/download');
    eq(utm('https://a/b?c=1'), 'https://a/b?c=1&utm_source=wallspring&utm_medium=referral');
});

test('Unsplash bad key message', async () => {
    const net = new FakeNet({json: [httpError(401)]});
    try {
        await SOURCES.unsplash.fetch(net, {}, {unsplash_key: 'bad'}, 1, 1, new Set());
        throw new Error('no error');
    } catch (e) {
        ok(e.message.includes('rejected'), e.message);
    }
});

for (const [name, fn] of tests) {
    try {
        await fn();
        passed++;
    } catch (e) {
        failed++;
        printerr(`FAIL ${name}: ${e.message}`);
    }
}
print(`${passed} passed, ${failed} failed`);
if (failed)
    System.exit(1);
