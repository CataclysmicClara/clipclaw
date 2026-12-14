<img src="https://raw.githubusercontent.com/CataclysmicClara/clipclaw/main/docs/icon.png" width="96" alt="ClipClaw icon">

# ClipClaw

A small desktop app for downloading videos with [yt-dlp](https://github.com/yt-dlp/yt-dlp). It runs on Windows, macOS and Linux, and every time you open it, it checks for new versions of yt-dlp, ffmpeg, ffprobe and deno and installs any updates.

Only download videos you have the right to download. Respect each site's terms and copyright law where you live.

## Install

**Windows, easiest:** download [install-clipclaw.bat](https://github.com/CataclysmicClara/clipclaw/raw/main/install-clipclaw.bat) and double-click it. It installs Python if you don't have it, then pipx and ClipClaw, sets up your PATH, downloads the tools and adds a Start menu shortcut. Run it again any time to update ClipClaw.

**Any system:** you need Python 3.10 or newer.

```
pipx install clipclaw
```

or

```
pip install clipclaw
```

Then run `clipclaw` (or `python -m clipclaw`).

The first launch downloads about 150 MB of tools, so give it a minute. Later launches only check for updates, which takes a few seconds.

**Linux:** tkinter isn't always installed with Python. If you get `No module named tkinter`, install it with your package manager, for example `sudo apt install python3-tk` on Debian or Ubuntu, or `sudo dnf install python3-tkinter` on Fedora.

## Using it

1. Paste one or more video links, one per line.
2. Pick a folder to save to.
3. Choose your options and press **Download**.

### Options

| Option | Default | What it does |
| --- | --- | --- |
| Convert to 1080p50 (MP4) | On | Downloads the best stream up to 1080p and re-encodes it to 1920x1080 at 50 fps, H.264 video with AAC audio. Videos that aren't 16:9 get black bars instead of being cropped or stretched. |
| Vertical videos: Rotate | Selected | Only applies when converting. Turns portrait videos 90 degrees clockwise so they fill the landscape frame. |
| Vertical videos: Pillarbox | | Keeps portrait videos upright in the middle of the frame with black bars on both sides. |
| Highest quality available | Selected | Only applies when conversion is off. Gets the best video and audio streams, whatever the format. This is often WebM or MKV. |
| Highest available MP4 | | Only applies when conversion is off. Gets the best MP4 stream. If a site has no MP4, it downloads the best format and remuxes it to MP4. |

Your settings are saved and come back next time you open the app.

### Extra sites

ClipClaw works with every site yt-dlp supports. It also bundles a yt-dlp plugin for News Corp Australia sites, such as NT News, news.com.au, the Herald Sun and The Daily Telegraph. Their video pages build the player with JavaScript, so yt-dlp can't find the video on its own. Paywalled videos still need a subscription.

A note on 50 fps: sources at 25 or 50 fps convert cleanly. A 30 or 60 fps source has frames duplicated or dropped to reach 50, which can look slightly uneven on smooth pans.

## Where the tools come from

All tools are downloaded from their official release channels over HTTPS and checked against the published SHA-256 checksums where one exists. Every redirect has to stay on HTTPS. For yt-dlp, ClipClaw also checks the checksum file's OpenPGP signature against yt-dlp's signing key (fingerprint `AC0C BBE6 848D 6A87 3464 AF4E 57CF 6593 3B5A 7581`), which is built into ClipClaw. If yt-dlp ever changes that key, yt-dlp updates stop with a message until a new ClipClaw ships the new key. The copy you already have keeps working.

| Tool | Windows and Linux | macOS |
| --- | --- | --- |
| yt-dlp | [yt-dlp releases](https://github.com/yt-dlp/yt-dlp/releases) | same |
| deno | [deno releases](https://github.com/denoland/deno/releases) | same |
| ffmpeg, ffprobe | [yt-dlp/FFmpeg-Builds](https://github.com/yt-dlp/FFmpeg-Builds) | [Martin Riedl's build server](https://ffmpeg.martin-riedl.de) |

deno is there because yt-dlp now needs a JavaScript runtime to download from YouTube.

They're installed in your user folder, not system-wide:

- Windows: `%LOCALAPPDATA%\clipclaw\bin`
- macOS: `~/Library/Application Support/clipclaw/bin`
- Linux: `~/.local/share/clipclaw/bin`

If you're offline when the app opens, it keeps using the copies it already has. On platforms with no official build (for example 32-bit ARM Linux), it uses whatever is on your `PATH`.

## Reporting bugs and requesting features

Press **Bugs / feature requests** at the bottom of the window, pick Bug or Feature request, type your message and press Send. ClipClaw adds your username (the Windows username on Windows), its version, your operating system and your Python version. You can also add your name, which is optional. "Include the log of this session" is ticked by default and adds the newest lines of the log box (video links and file names, with your home folder shown as ~), trimmed to fit. Reports go to a public ntfy.sh topic. Only the report's title and the name you typed can be read there. Your message, the log, your username and the system details are encrypted, and only the developer can read them.

### Reading encrypted reports (developer)

Reports are locked with a public key built into ClipClaw (`BUILTIN_PUBLIC_KEY` in `src/clipclaw/feedback.py`). The matching private key stays on your own computer.

One-time setup:

1. Run `clipclaw-keys new`. It saves your private key to `~/clipclaw-reports.key` and prints the public key and its key ID.
2. Back up the key file, for example in your password manager. If you lose it, reports locked with its public key can never be read. Never commit it or share it.
3. Paste the public key into `BUILTIN_PUBLIC_KEY` and release a new version. The public key is safe to publish.

To read reports:

- `clipclaw-decrypt` fetches the topic (ntfy keeps messages for about 12 hours) and prints each report decrypted.
- `clipclaw-decrypt --paste` decrypts a report you copied from the ntfy app or web page.
- `clipclaw-decrypt saved.txt` decrypts every report in a text file.
- Use `--key FILE` (repeatable) or `CLIPCLAW_REPORT_KEY` for a key in another place. If you ever make a new key, keep the old file and pass both, because each report names the key ID it needs.

`clipclaw-keys show` prints the public key for your key file if you need it again.

## Updating the app itself

ClipClaw checks PyPI for a newer version of itself when it opens. If there is one, you can choose **Update** or stay on your current version. On Windows, Update closes ClipClaw and runs the installer in a new window. On macOS and Linux, it upgrades with pip and restarts the app. If you're offline, it skips the check without a message.

You can also update by hand. On Windows, run `install-clipclaw.bat` again. `pipx upgrade clipclaw` doesn't work for a copy the installer set up, because the installer pins the exact release file it downloaded. On macOS and Linux, if you installed with `pipx install clipclaw`, run `pipx upgrade clipclaw`.

## Development

```
pip install -e ".[test]"
pytest
python tests/smoke.py   # downloads the real tools and converts a test clip
```

### Releasing

1. Create a GitHub release with a new tag like `v0.1.9`. The tag sets the version on PyPI.
2. The `Publish to PyPI` workflow builds and uploads it using PyPI trusted publishing.
3. Optionally bump `__version__` in `src/clipclaw/__init__.py` to match, so local builds show the right number.

One-time setup: on pypi.org, go to Your account > Publishing and add a pending publisher with project `clipclaw`, your GitHub repo, workflow `publish.yml` and environment `pypi`.

## License

MIT. The downloaded tools have their own licenses. The ffmpeg builds are GPL.
