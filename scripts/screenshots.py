"""Recapture every screenshot in the user guide.

    python scripts/screenshots.py [--out docs/guide/screenshots] [--version 0.2.6]

Runs on Linux. It opens ClipClaw in a virtual screen (Xvfb, started for
you through xvfb-run when there's no display), puts each window into the
state the guide shows and saves a picture of it. Nothing goes online: the
tools, the update check, the language lookup and the downloads are
example data, so the pictures look the same on every run.

Needs Pillow (pip install pillow) and Xvfb (sudo apt install xvfb).
The guide names each picture by file name, so a new layout only needs
this script run again. To add a picture, add a scene below and point the
guide at its file.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
import types
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DEFAULT_OUT = REPO / "docs" / "guide" / "screenshots"


def _relaunch_in_xvfb() -> None:
    if os.environ.get("DISPLAY") or not sys.platform.startswith("linux"):
        return
    if not shutil.which("xvfb-run"):
        sys.exit("No display and no xvfb-run. Install Xvfb (sudo apt install xvfb) or run this on a desktop.")
    cmd = ["xvfb-run", "-a", "-s", "-screen 0 1600x1200x24", sys.executable, *sys.argv]
    sys.exit(subprocess.call(cmd))


def _released_version() -> str | None:
    """The newest vX.Y.Z tag, which is what the published app shows."""
    try:
        out = subprocess.run(
            ["git", "-C", str(REPO), "tag", "--list", "v[0-9]*", "--sort=-v:refname"],
            capture_output=True, text=True, check=True,
        ).stdout.split()
    except (OSError, subprocess.CalledProcessError):
        return None
    return out[0][1:] if out else None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="folder for the pictures")
    parser.add_argument("--version", help="version to show in the window (default: newest git tag)")
    parser.add_argument("--only", nargs="*", help="only these pictures, by name without .png")
    args = parser.parse_args()
    _relaunch_in_xvfb()

    # Keep the real settings and tools out of it.
    work = Path(tempfile.mkdtemp(prefix="clipclaw-shots-"))
    os.environ["CLIPCLAW_CONFIG_DIR"] = str(work / "config")
    os.environ["CLIPCLAW_DATA_DIR"] = str(work / "data")
    sys.path.insert(0, str(REPO / "src"))

    shots = Shots(args.out, args.version or _released_version())
    shots.run(set(args.only or []))
    shutil.rmtree(work, ignore_errors=True)


# ----------------------------------------------------------- example data

URL = "https://www.youtube.com/watch?v=Xq3vT9bLm2A"
URLS = [URL, "https://www.youtube.com/watch?v=Pm7eL2wQx0c", "https://vimeo.com/824519306"]
DOWNLOADS = "/home/you/Downloads"
LIVE_ID = "Lv9sKy2Ncam"
LIVE_URL = f"https://www.youtube.com/watch?v={LIVE_ID}"
LIVE_DATE = "2026-12-16 21_04"
VERSIONS = {
    "yt-dlp": "2026.12.12",
    "ffmpeg": "N-129999-g28c10b376f-20261215",
    "ffprobe": "N-129999-g28c10b376f-20261215",
    "deno": "2.9.9",
    "gallery-dl": "1.32.22",
    "you-get": "0.4.1743",
    "Instaloader": "4.16.1",
}
# Links of each kind, for the picture of the tool names beside the links.
MIXED_URLS = [
    "https://www.instagram.com/p/C1a2b3c4d5e/",
    "https://www.pixiv.net/en/artworks/112233445",
    "https://x.com/someone/status/1860000000000000000",
]


def ad_removed_picture(path: Path) -> None:
    """The "Ad Removed" screen, as it is in a 1080p recording."""
    from PIL import Image

    from clipclaw.adcard import AdCard

    # What it needs to know of a 1080p stream's settings.
    sps = {"mb_width": 120, "mbs": 120 * 68, "crop": (0, 0, 0, 8)}
    card = AdCard(b"", b"", sps, {"cabac": False}, [
        "Ad Removed", "Stream resumes at 6:29 in block 002", "16:29 in the whole recording"])
    picture = Image.frombytes("L", (card.width, card.height), card._luma).crop((0, 0, 1920, 1080))
    picture = picture.point(lambda v: max(0, min(255, round((v - 16) * 255 / 219))))
    path.parent.mkdir(parents=True, exist_ok=True)
    picture.resize((840, 473), Image.LANCZOS).convert("RGB").save(path, optimize=True)
    print(f"saved {path.name}  840x473")


class Shots:
    def __init__(self, out: Path, version: str | None) -> None:
        import tkinter as tk

        from clipclaw import __version__, gui, selfupdate, settings, tools
        from clipclaw.downloader import Languages, Tools

        self.tk, self.gui, self.settings_mod, self.tools_mod = tk, gui, settings, tools
        self.Languages = Languages
        self.out = out
        self.version = version or __version__
        self.newer = _bump(self.version)
        # Show the released version, as a user would see it.
        gui.__version__ = self.version
        selfupdate.__version__ = self.version
        bindir = Path("/home/you/.local/share/clipclaw/bin")
        self.pylib = bindir.parent / "pylib"
        self.fake_tools = Tools(bindir / "yt-dlp", bindir / "ffmpeg", bindir / "ffprobe", bindir / "deno",
                                {name: self.pylib for name in tools.extras.EXTRA_TOOLS})
        gui.extras.available = lambda: dict(self.fake_tools.extras)
        gui.find_tools = lambda: self.fake_tools if self.tools_ready else None
        tools.update_all = self._update_all
        selfupdate.status = lambda: self.app_status
        self.tools_ready = True
        self.tool_states: dict = {}
        self.app_status = ("current", None, None)
        self.hold_tool_check = False

    # The stand-ins for the network.

    def _update_all(self, log=print, progress=None, extras_enabled=True):
        for name in ("yt-dlp", "deno", "ffmpeg"):
            log(f"Checking {name}...")
        if self.hold_tool_check:
            if progress:
                progress("ffmpeg", 44_249_907, 103_075_840)
            time.sleep(3600)  # stays "Checking..." for the first-launch picture
        result = self.tools_mod.UpdateResult()
        for name, version in VERSIONS.items():
            state, message = self.tool_states.get(name, ("ok", "Up to date"))
            if name in self.fake_tools.extras:
                path = self.pylib
            else:
                path = getattr(self.fake_tools, "ytdlp" if name == "yt-dlp" else name)
            if state == "missing":
                result.tools[name] = self.tools_mod.ToolStatus(name, None, "", "error", "Download failed: no connection")
            else:
                result.tools[name] = self.tools_mod.ToolStatus(name, path, version, state, message)
        return result

    # Each picture starts from a fresh window with these settings.

    def window(self, **settings):
        s = self.settings_mod.Settings(output_dir=DOWNLOADS, **settings)
        self.settings_mod.save(s)
        root = self.root = self.tk.Tk()
        root.option_add("*Text.insertWidth", 0)  # no blinking cursor in the pictures
        app = self.gui.App(root)
        self.pump(400)
        return root, app

    def pump(self, ms: int) -> None:
        end = time.monotonic() + ms / 1000
        while time.monotonic() < end:
            self.root.update()
            time.sleep(0.02)

    def links(self, app, urls) -> None:
        app.url_text.delete("1.0", "end")
        app.url_text.insert("1.0", "\n".join(urls))

    def save(self, name: str, *windows) -> None:
        from PIL import ImageGrab

        self.root.update_idletasks()
        self.pump(250)
        boxes = []
        for w in windows:
            w.update_idletasks()
            x, y = w.winfo_rootx(), w.winfo_rooty()
            boxes.append((x, y, x + w.winfo_width(), y + w.winfo_height()))
        box = (min(b[0] for b in boxes), min(b[1] for b in boxes),
               max(b[2] for b in boxes), max(b[3] for b in boxes))
        self.out.mkdir(parents=True, exist_ok=True)
        ImageGrab.grab(bbox=box).convert("RGB").save(self.out / f"{name}.png", optimize=True)
        print(f"saved {name}.png  {box[2] - box[0]}x{box[3] - box[1]}")

    def popdown(self, box):
        """Open a drop-down list and return its window, to include it in the picture."""
        self.root.tk.call("ttk::combobox::Post", str(box))
        self.pump(200)
        return _Raw(self.root, self.root.tk.call("ttk::combobox::PopdownWindow", str(box)))

    def run(self, only: set) -> None:
        scenes = [name for name in dir(self) if name.startswith("shot_")]
        scenes.sort(key=lambda n: getattr(self, n).__code__.co_firstlineno)
        for scene in scenes:
            name = scene[5:].replace("_", "-")
            if only and name not in only:
                continue
            # Every scene starts with the tools up to date.
            self.tools_ready, self.tool_states, self.hold_tool_check = True, {}, False
            self.app_status = ("current", None, None)
            getattr(self, scene)(name)
            try:
                for job in self.root.tk.splitlist(self.root.tk.call("after", "info")):
                    self.root.tk.call("after", "cancel", job)
                self.root.destroy()
            except self.tk.TclError:
                pass

    # ------------------------------------------------------------ scenes
    # In the order the guide shows them.

    def shot_first_launch(self, name):
        self.hold_tool_check = True
        self.tools_ready = False
        self.root, app = self.window()
        self.save(name, self.root)

    def shot_ready(self, name):
        self.root, app = self.window()
        self.links(app, [URL])
        self.save(name, self.root)

    def shot_tools_open(self, name):
        self.root, app = self.window(show_tools=True)
        self.links(app, [URL])
        self.save(name, self.root)

    def shot_link_tools(self, name):
        self.root, app = self.window()
        self.links(app, MIXED_URLS)
        self.save(name, self.root)

    def shot_tools_flag(self, name):
        self.tool_states = {
            "yt-dlp": ("error", "Update failed, using the copy already installed"),
            "deno": ("missing", ""),
        }
        self.root, app = self.window()
        self.links(app, [URL])
        self.save(name, self.root)

    def shot_guide_window(self, name):
        self.root, app = self.window()
        app.open_guide()
        self.pump(600)
        win = self.gui.guide._open[id(self.root)].win
        self.save(name, win)

    def shot_convert_off(self, name):
        self.root, app = self.window(convert_1080p50=False)
        self.links(app, [URL])
        self.save(name, self.root)

    def shot_audio_only(self, name):
        self.root, app = self.window(audio_only=True, audio_format="m4a")
        self.links(app, [URL])
        self.save(name, self.root)

    def shot_live_stream(self, name):
        self.root, app = self.window(live_wait=True, live_split=True)
        self.links(app, [LIVE_URL])
        app.live_var.set(True)
        app._toggle_live()
        self.save(name, self.root)

    def shot_advanced_open(self, name):
        self.root, app = self.window(show_advanced=True)
        self.links(app, [URL])
        self.save(name, self.root)

    def shot_audio_language_list(self, name):
        self.root, app = self.window(show_advanced=True)
        self.links(app, [URL])
        self.save(name, self.root, self.popdown(app.audio_lang_box))

    def shot_languages_found(self, name):
        self.root, app = self.window(show_advanced=True)
        self.links(app, [URL])
        found = self.Languages(audio=["en", "es", "fr", "de"], original="en", subs=["en", "es"], auto=["en", "de", "fr", "ja"])
        app._log(f"Finding the audio and subtitle languages of {URL}")
        app._show_languages(URL, found, None)
        self.save(name, self.root, self.popdown(app.audio_lang_box))

    def shot_subtitles_list(self, name):
        self.root, app = self.window(show_advanced=True, burn_subs=True)
        self.links(app, [URL])
        self.save(name, self.root, self.popdown(app.subs_lang_box))

    def shot_cookies_list(self, name):
        self.root, app = self.window(show_advanced=True, cookies_browser="firefox")
        self.links(app, [URL])
        app.cookies_on_var.set(True)
        app._apply_option_states()
        self.save(name, self.root, self.popdown(app.cookies_box))

    def shot_part_of_video(self, name):
        self.root, app = self.window(show_advanced=True)
        self.links(app, [URL])
        app.section_var.set(True)
        app.start_var.set("1:00")
        app.end_var.set("2:30")
        app._apply_option_states()
        self.save(name, self.root)

    def shot_advanced_summary(self, name):
        self.root, app = self.window(audio_lang="es", burn_subs=True, playlists=True)
        self.links(app, [URL])
        app.section_var.set(True)
        app.start_var.set("1:00")
        app.end_var.set("2:30")
        app._apply_option_states()
        self.save(name, self.root)

    def _busy(self, app, lines, status, pct, prefix="[1/3] "):
        self.links(app, URLS)
        app.job = types.SimpleNamespace(cancel=lambda: None)
        app._set_busy(True)
        for line in lines:
            app._log(line)
        app.item_prefix = prefix
        app._handle_event(("progress", status, pct))

    def _downloading(self, app):
        vid = URL.rsplit("=", 1)[1]
        self._busy(app, [
            f"Downloading {URL}",
            f"[youtube] Extracting URL: {URL}",
            f"[youtube] {vid}: Downloading webpage",
            f"[youtube] {vid}: Downloading tv samsung player API JSON",
            f"[youtube] {vid}: Downloading android vr player API JSON",
            f"[info] {vid}: Downloading 1 format(s): 299+251",
            f"[download] Destination: {DOWNLOADS}/.clipclaw-4f2a/Big Buck Bunny [{vid}].f299.mp4",
        ], "Downloading  4.21MiB/s  ETA 00:41", 37.0)

    def shot_downloading(self, name):
        self.root, app = self.window()
        self._downloading(app)
        self.save(name, self.root)

    def shot_converting(self, name):
        self.root, app = self.window()
        vid = URL.rsplit("=", 1)[1]
        self._busy(app, [
            f"[Merger] Merging formats into \"{DOWNLOADS}/.clipclaw-4f2a/Big Buck Bunny [{vid}].webm\"",
            "Converting with the NVIDIA graphics card (NVENC).",
            "Converting to 1080p50 (2560x1440 landscape)",
        ], "Converting to 1080p50  ETA 0:12", 64.0)
        self.save(name, self.root)

    def shot_ad_removed(self, name):
        # Not a picture of the window, so it's drawn without one.
        self.root = self.tk.Tk()
        ad_removed_picture(self.out / f"{name}.png")

    def shot_recording(self, name):
        self.root, app = self.window(live_convert=True)
        app.live_var.set(True)
        app._toggle_live()
        self._busy(app, [
            f"Recording {LIVE_URL}",
            f"[youtube] Extracting URL: {LIVE_URL}",
            f"[youtube] {LIVE_ID}: Downloading webpage",
            f"[info] {LIVE_ID}: Downloading 1 format(s): 301",
            f"[download] Destination: {DOWNLOADS}/Night sky live cam {LIVE_DATE} [{LIVE_ID}].mp4",
        ], "Recording  12:34  85.2 MB", None, prefix="")
        self.links(app, [LIVE_URL])
        app._handle_event(("recording", True))
        self.save(name, self.root)

    def shot_raw_log(self, name):
        self.root, app = self.window()
        self._downloading(app)
        app.raw_log_var.set(True)
        app._redraw_log()
        self.save(name, self.root)

    def shot_retry_failed(self, name):
        self.root, app = self.window()
        self.links(app, URLS)
        for line in (
            f"Downloading {URLS[0]}",
            f"Downloading {URLS[1]}",
            f"Failed: ERROR: [youtube] {URLS[1].rsplit('=', 1)[1]}: Video unavailable. This video is private",
            f"Downloading {URLS[2]}",
        ):
            app._log(line)
        done = [Path(DOWNLOADS) / "Big Buck Bunny [Xq3vT9bLm2A] [1080p50].mp4",
                Path(DOWNLOADS) / "Sintel trailer [824519306] [1080p50].mp4"]
        app._handle_event(("download_done", done, [(URLS[1], False)], False))
        self.save(name, self.root)

    def shot_feedback(self, name):
        self.root, app = self.window()
        app._log(f"Downloading {URL}")
        app.open_feedback()
        self.pump(300)
        dlg = [w for w in self.root.winfo_children() if isinstance(w, self.tk.Toplevel)][-1]
        dlg.geometry("+0+0")
        self.save(name, dlg)

    def shot_pixiv_sign_in(self, name):
        """The Sign in to Pixiv window as Windows shows it, where the browser
        hands the code straight to ClipClaw, waiting for the sign-in."""
        import webbrowser

        from clipclaw import pixiv

        handler = pixiv.register_handler, pixiv.unregister_handler, webbrowser.open
        pixiv.register_handler, pixiv.unregister_handler = (lambda: True), (lambda: None)
        webbrowser.open = lambda url: True
        try:
            self.root, app = self.window(show_advanced=True)
            app.open_pixiv_sign_in()
            self.pump(300)
            dlg = app.pixiv_dlg
            [b for b in _buttons(dlg) if b.cget("text") == "Open Pixiv sign-in"][0].invoke()
            dlg.geometry("+0+0")
            self.save(name, dlg)
        finally:
            pixiv.register_handler, pixiv.unregister_handler, webbrowser.open = handler

    def shot_update_offer(self, name):
        self.root, app = self.window()
        app.pending_update = (self.newer, "https://files.pythonhosted.org/example.whl")
        app._offer_app_update()
        self.pump(300)
        dlg = [w for w in self.root.winfo_children() if isinstance(w, self.tk.Toplevel)][-1]
        dlg.grab_release()
        self.save(name, dlg)


def _buttons(widget):
    """Every ttk button inside widget."""
    for child in widget.winfo_children():
        if child.winfo_class() == "TButton":
            yield child
        yield from _buttons(child)


class _Raw:
    """A Tk window that Python made no widget for, such as a drop-down list."""

    def __init__(self, root, path: str) -> None:
        self.root, self.path = root, str(path)

    def update_idletasks(self) -> None:
        self.root.update_idletasks()

    def __getattr__(self, name: str):
        if name.startswith("winfo_"):
            return lambda: int(self.root.tk.call("winfo", name[6:], self.path))
        raise AttributeError(name)


def _bump(version: str) -> str:
    """0.2.5 -> 0.2.6, for the example update."""
    parts = version.split(".")
    try:
        parts[-1] = str(int(parts[-1]) + 1)
    except ValueError:
        return version + ".1"
    return ".".join(parts)


if __name__ == "__main__":
    main()
