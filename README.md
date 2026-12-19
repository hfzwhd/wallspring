# Wallspring

Fresh desktop wallpapers, right from the GNOME top bar. Wallspring lives next to the system menu,
with a countdown to the next wallpaper change that ticks every second. Click it and everything
is in one popup:

- the current wallpaper with its title and photo credit (click it to open the photo's page)
- a big countdown, the schedule and a **Next** button
- your six most recent earlier wallpapers: click one to set it again
- how often to change the wallpaper, and which source to use
- **Settings** (the gear): fit, the countdown in the top bar, keys and search words for each source,
  and the download folder

<img src="docs/topbar.png" alt="The Wallspring popup open from the top bar, with the countdown" width="384"> <img src="docs/settings.png" alt="Wallspring settings inside the popup" width="448">

There is no separate app window. The popup is the whole app.

| Source | Key needed? | Notes |
|---|---|---|
| Bing photo of the day | No | Today's photo, or one from the last week |
| NASA picture of the day | No (optional free key) | Random from the archive, or today's |
| Wallhaven | No | Search words; safe-for-work only |
| Unsplash | **Yes, your own** | Themes (topics), search words or public collections |

Works on GNOME 46 to 51. Tested on GNOME 51 (Ubuntu 26.10).

## Install

1. Download `Wallspring-<version>-x86_64.AppImage` from the
   [latest release](https://github.com/hfzwhd/wallspring/releases/latest).
2. Make it executable. In Files, right-click it, choose **Properties** and turn on
   **Executable as Program**. Or in a terminal: `chmod +x Wallspring-*.AppImage`.
3. Double-click it. It opens no window. It puts Wallspring in place, turns it on and shows a notification.
4. **Log out and back in once.** GNOME only loads new top-bar add-ons at login. After that,
   Wallspring is in the top bar at every login.

The same steps update Wallspring. Log out and back in after an update to load the new version.
After installing you can delete the AppImage.

To remove Wallspring, run `./Wallspring-*.AppImage --uninstall`, or turn it off in the Extensions app.
Your settings, history and photos are kept.

If you used Wallspring 0.1 or 0.2 (the separate app), the installer removes its app-grid entry,
start-at-login entry and background timer. Your settings and history carry over.

If the AppImage does not start, install FUSE (`sudo apt install fuse3`) or run it with
`--appimage-extract-and-run`.

Other ways to install:

- From a source checkout: `./install.sh` (or `./install.sh --uninstall`).
- With GNOME's own tool: `gnome-extensions install wallspring@hfzwhd.github.io.zip` (the zip is on
  each release), then log out and back in and run `gnome-extensions enable wallspring@hfzwhd.github.io`.

## Using Unsplash

Unsplash photos need your own free Access Key:

1. Sign in at <https://unsplash.com/oauth/applications> and create a new application.
2. Copy its **Access Key** (not the Secret Key).
3. In the Wallspring popup open **Settings → Unsplash**, paste the key and press Enter.

The key is stored in GNOME Keyring (or in a private file when the keyring is unavailable), never in
the settings file. A new (demo) Unsplash app allows 50 requests an hour, far more than Wallspring needs.

Wallspring follows the [Unsplash API guidelines](https://help.unsplash.com/api-guidelines/unsplash-api-guidelines):
images are loaded from the URLs the API returns, each wallpaper change is reported to Unsplash's download
endpoint, and the photographer and Unsplash are credited. Wallspring is not affiliated with or
endorsed by Unsplash.

## How it works

- Wallspring is a GNOME Shell add-on (`~/.local/share/gnome-shell/extensions/wallspring@hfzwhd.github.io`).
- Settings: `~/.config/wallspring/config.json`. History: `~/.local/share/wallspring/history.json`.
  Small previews: `~/.local/share/wallspring/thumbs/`. Photos: `~/Pictures/Wallspring` (you can change it).
- The wallpaper is set for both light and dark style (`org.gnome.desktop.background`).
- "Every day" changes it once per calendar day, just after midnight; "every week" seven days on.
  Hourly intervals count from the last change. Changes happen while you are logged in. A change that
  was due while you were logged out happens right after you log in.
- GNOME shows one wallpaper on all monitors. Use **Settings → Fit → Span monitors** to stretch one
  photo across them.

## Project layout

```
.
├── extension/wallspring@hfzwhd.github.io/   the whole app
│   ├── extension.js             top-bar icon, countdown and popup
│   ├── lib/engine.js            settings, history, downloads, previews, schedule, setting the wallpaper
│   ├── lib/sources.js           Bing, NASA APOD, Wallhaven and Unsplash
│   ├── lib/net.js               HTTP with libsoup 3
│   ├── stylesheet.css
│   └── icons/
├── packaging/appimage/
│   ├── AppRun                   the installer the AppImage runs
│   └── build.sh                 builds the AppImage and the add-on zip
├── tests/js/                    tests (gjs -m tests/js/test_sources.js)
├── data/icons/                  app icon
├── docs/                        screenshots
├── .github/workflows/appimage.yml   tests, builds, and attaches the AppImage and zip to releases
└── install.sh                   install from a source checkout
```

## Development

```sh
gjs -m tests/js/test_sources.js        # unit tests
gjs -m tests/js/live_nasa_check.js     # try NASA's live sites
packaging/appimage/build.sh            # dist/Wallspring-<version>-x86_64.AppImage and the zip
./install.sh                           # install this checkout, then log out and back in
```

## License

MIT. Photos belong to their creators; see each source's terms.
