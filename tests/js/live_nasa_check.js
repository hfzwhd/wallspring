// Fetch a real NASA picture through every route, to notice when NASA's sites change.
// Informational only: gjs -m tests/js/live_nasa_check.js
import GLib from 'gi://GLib';
import {Net} from '../../extension/wallspring@hfzwhd.github.io/lib/net.js';
import {SOURCES} from '../../extension/wallspring@hfzwhd.github.io/lib/sources.js';

const loop = new GLib.MainLoop(null, false);
const net = new Net();
(async () => {
    for (const [name, fn] of [['API', SOURCES.nasa._fromApi], ['science.nasa.gov', SOURCES.nasa._fromScience],
        ['apod.nasa.gov', SOURCES.nasa._fromSite]]) {
        for (const mode of ['today', 'random']) {
            try {
                const p = await fn.call(SOURCES.nasa, net, mode, new Set(), {});
                print(`ok   ${name} ${mode}: ${p.id} ${p.title} ${p.image_url}`);
            } catch (e) {
                print(`FAIL ${name} ${mode}: ${e.message}`);
            }
        }
    }
    loop.quit();
})();
loop.run();
