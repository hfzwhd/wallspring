# Wallspring

Fresh desktop wallpapers for GNOME. Wallspring picks a photo from the source you choose, sets it as your
wallpaper (light and dark style), and can change it every hour, day or week in the background.

![Wallspring showing the current wallpaper, its credit, and earlier wallpapers](docs/screenshot.png)

Sources:

| Source | Key needed? | Notes |
|---|---|---|
| Bing photo of the day | No | Today's photo, or one from the last week |
| NASA picture of the day | No (optional free key) | Random from the archive, or today's |
| Wallhaven | No | Search words; safe-for-work only |
| Unsplash | **Yes, your own** | Themes (topics), search words or public collections |

## In the top bar

Wallspring stays in the GNOME top bar, like the Unsplash Wallpapers app does in the macOS menu bar.
The countdown next to its icon ticks down to the next wallpaper change every second, so you can
always see it is running. Click the icon for:

- the next change time and the current wallpaper with its credit
- **Next Wallpaper**
- **Earlier Wallpapers**: click one to set it again
- how often to change, which source, and whether the countdown shows in the top bar
- Open Wallspring, Preferences, Open Download Folder and Quit

Double-click the icon to open the Wallspring window. Closing the window keeps Wallspring in the
top bar, and it starts there again at every login. Turn this off in **Preferences → Show in the top
bar**. While Wallspring runs it changes the wallpaper right on time. When it doesn't, the background
timer still changes it within 15 minutes.

<img src="docs/topbar.png" alt="The Wallspring menu open from the top bar, with the countdown" width="540">

The icon uses the standard tray (StatusNotifierItem) support that Ubuntu turns on by default
("Ubuntu AppIndicators" in the Extensions app). On other GNOME systems, install the
[AppIndicator and KStatusNotifierItem Support](https://extensions.gnome.org/extension/615/appindicator-support/)
extension. Without it, Wallspring works as a normal window. Tested on GNOME 51 (Ubuntu 26.10).

Features: a Next Wallpaper button, a list of earlier wallpapers you can set again with one click, photo
credit and location, a download folder you choose, automatic clean-up of old downloads, and a
`wallspring-cli` command for scripts and keyboard shortcuts.

## Install

### AppImage (recommended)

1. Download `Wallspring-<version>-x86_64.AppImage` from the
   [latest release](https://github.com/hfzwhd/wallspring/releases/latest).
2. Make it executable. In Files, right-click the AppImage, choose **Properties** and turn on
   **Executable as Program**. Or in a terminal: `chmod +x Wallspring-*.AppImage`.
3. Double-click it.

On first launch Wallspring adds itself to the app grid, the top bar and the start-at-login list,
and turns on its background timer, all pointing at the AppImage file. If you move the file, open it once from the new place. To remove
the app-grid entry, start-at-login entry and timer, run `./Wallspring-*.AppImage --cli uninstall`, then delete the file.

If it does not start, check that FUSE is installed (`sudo apt install fuse3`), or run it with `--appimage-extract-and-run`.

The AppImage bundles Python, GTK 4 and libadwaita, so nothing else needs installing.

### From source

```sh
git clone https://github.com/hfzwhd/wallspring.git
cd wallspring
./install.sh
```

The script installs any missing system packages (`python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 gir1.2-secret-1`),
copies Wallspring into `~/.local`, adds it to the app grid, and turns on a background timer.
Uninstall with `./install.sh --uninstall`.

## Using Unsplash

Unsplash photos need your own free Access Key:

1. Sign in at <https://unsplash.com/oauth/applications> and create a new application.
2. Copy its **Access Key** (not the Secret Key).
3. In Wallspring open **Preferences → Sources → Unsplash**, paste the key and press the check button.

The key is stored in GNOME Keyring and never written to the config file. A new (demo) Unsplash app allows
50 requests an hour, which is far more than Wallspring needs.

Wallspring follows the [Unsplash API guidelines](https://help.unsplash.com/api-guidelines/unsplash-api-guidelines):
images are loaded from the URLs the API returns, each wallpaper change is reported to Unsplash's download
endpoint, and the photographer and Unsplash are credited with links. Wallspring is not affiliated with or
endorsed by Unsplash.

## Command line

With the AppImage, use `./Wallspring-*.AppImage --cli <command>`; from source, `wallspring-cli <command>`.

```sh
wallspring-cli next                  # new wallpaper now
wallspring-cli next --source nasa    # one-off from another source
wallspring-cli current               # show the current photo and its credit
wallspring-cli status                # is the background timer running? when is the next change?
wallspring-cli setup                 # (re)install and start the background timer, showing any error
wallspring-cli sources               # list sources
wallspring-cli set interval hourly   # manual, hourly, 3hours, daily or weekly
wallspring-cli set source nasa       # bing, unsplash, nasa or wallhaven
wallspring-cli apply PATH            # set an earlier wallpaper from the history again
```

Tip: bind `wallspring-cli next` to a keyboard shortcut in Settings → Keyboard → Custom Shortcuts.

## How it works

- Settings: `~/.config/wallspring/config.json`. History: `~/.local/share/wallspring/history.json`.
- The wallpaper is set with `gsettings` (`org.gnome.desktop.background picture-uri` and `picture-uri-dark`).
- A systemd user timer (`wallspring.timer`) runs `wallspring-cli tick` every 15 minutes and at login;
  it only changes the wallpaper when your chosen interval has passed. Choosing "Only when I ask" turns it off.
- The top-bar icon is part of the app (`wallspring/tray.py`, over D-Bus). `wallspring --background`
  starts it without a window; `~/.config/autostart/io.github.hfzwhd.Wallspring.desktop` runs that at login.
  Only one wallpaper change runs at a time, whether the app, the menu or the timer asks.
- GNOME shows one wallpaper on all monitors. Use **Fit → Span monitors** to stretch one photo across them.

## Project layout

```
.
├── wallspring/                  the app (Python package)
│   ├── app.py                   GTK 4 / libadwaita window and preferences
│   ├── cli.py                   wallspring-cli: next, tick, apply, set, current, sources, uninstall
│   ├── core.py                  fetch → download → set wallpaper → record history
│   ├── config.py                settings (JSON) and keys (GNOME Keyring)
│   ├── history.py               earlier wallpapers list
│   ├── thumbs.py                small previews of recent wallpapers
│   ├── tray.py                  top-bar icon, countdown label and menu (StatusNotifierItem + dbusmenu)
│   ├── topbar.py                what the top-bar menu shows and does; changes the wallpaper on time
│   ├── wallpaper.py             sets the wallpaper with gsettings
│   ├── timer.py                 turns the systemd user timer on/off
│   ├── integrate.py             app-grid entry, icon, timer units, start at login
│   ├── hostenv.py               clean environment for host commands
│   ├── net.py                   HTTP helpers (standard library only)
│   └── sources/
│       ├── base.py              Photo and Source base classes
│       ├── bing.py              Bing photo of the day
│       ├── nasa.py              NASA APOD (API, science.nasa.gov, archive)
│       ├── unsplash.py          Unsplash, with your own Access Key
│       └── wallhaven.py         Wallhaven, safe-for-work only
├── data/
│   ├── icons/                   app icon (SVG)
│   ├── systemd/                 wallspring.service + wallspring.timer
│   └── io.github.hfzwhd.Wallspring.desktop
├── packaging/appimage/
│   ├── build.sh                 builds the AppImage from Ubuntu 24.04 packages
│   └── AppRun                   AppImage entry point
├── tests/                       unit tests (no network or GTK needed)
├── docs/                        screenshots
├── .github/workflows/appimage.yml   tests, builds, and attaches the AppImage to releases
├── install.sh                   install from source into ~/.local
└── pyproject.toml
```

## Development

```sh
packaging/appimage/build.sh                  # build the AppImage (Ubuntu 24.04, x86_64)
python3 -m unittest discover -s tests -t .   # tests need no network or GTK
python3 -m wallspring.app                   # run from the source tree
```

## License

MIT. Photos belong to their creators; see each source's terms.
