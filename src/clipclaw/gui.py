"""Tkinter window. Tkinter ships with Python, so the app has no GUI dependency."""

from __future__ import annotations

import functools
import os
import queue
import struct
import subprocess
import sys
import threading
import webbrowser
import _tkinter
import tkinter as tk
import tkinter.font as tkfont
import zlib
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Dict, List, Optional, Tuple

from . import (
    __version__,
    extras,
    feedback,
    friendly,
    guide,
    paths,
    pixiv,
    router,
    selfupdate,
    settings as settings_mod,
    subtitles,
    tools as tools_mod,
)
from .downloader import (
    Cancelled,
    Job,
    Languages,
    Tools,
    find_languages,
    find_leftovers,
    find_tools,
    parse_section,
)
from .settings import (
    AUDIO_M4A,
    AUDIO_MP3,
    COOKIE_BROWSERS,
    LIVE_SPLIT_MAX_MINUTES,
    QUALITY_BEST,
    QUALITY_MP4,
    VERTICAL_PILLARBOX,
    VERTICAL_ROTATE,
)

POLL_MS = 80
# Characters next to each link for the tool it goes to, "Instaloader/yt-dlp".
ROUTE_CHARS = 18

ORIGINAL_AUDIO = "Original language"
# The two buttons that open and close a section, and the text they show.
TOOLS_SHOW = "Show tools and versions"
TOOLS_HIDE = "Hide tools and versions"
ADV_SHOW = "Show advanced options"
ADV_HIDE = "Hide advanced options"
PIXIV_SIGN_IN = "Sign in to Pixiv"
# The button above Retry failed says this while a live stream is
# recording (or waiting to start), and Cancel the rest of the time.
STOP_RECORDING = "Stop recording"
CANCEL = "Cancel"
LIVE_NOW = "now"
LIVE_START = "start"
# Status colours, the same in the Tools box and the flags beside it.
GREEN = "#1a7f37"
AMBER = "#9a6700"
RED = "#cf222e"
GREY = "#666"
# The Download button's colours on Windows and Linux. On macOS it's the
# system's own blue default button instead.
DOWNLOAD_BG = "#1f6feb"
DOWNLOAD_BG_ACTIVE = "#1858c4"
DOWNLOAD_BG_PRESSED = "#144aa6"
DOWNLOAD_BG_OFF = "#a8b3c2"

# A link to download, and whether to split it into one link per video
# first when "Download whole playlists" is on.
Item = Tuple[str, bool]


# The size of the flat middle of the Download button's pictures. Bigger
# than the button ever gets, so Tk draws it in one piece (see _rounded_png).
ROUNDED_MIDDLE = (800, 200)


def _rounded_png(colour: str, radius: int, middle: Tuple[int, int] = ROUNDED_MIDDLE) -> bytes:
    """A PNG of a filled rectangle with rounded, smoothed corners.

    Tk keeps the corners as drawn and tiles the middle to the button's
    size. The middle is bigger than the button, so it takes one tile. A
    small middle took thousands: on Windows each tile of a picture with
    see-through corners is blended on its own, and redrawing the button
    took about 0.2 seconds, so the window showed half-drawn every time
    it changed size."""
    r, g, b = (int(colour[i:i + 2], 16) for i in (1, 3, 5))
    width, height = radius * 2 + middle[0], radius * 2 + middle[1]
    samples = 4
    # How much of each pixel of the top-left corner the circle covers.
    corner = []
    for y in range(radius):
        line = []
        for x in range(radius):
            covered = 0
            for sy in range(samples):
                for sx in range(samples):
                    dx = radius - (x + (sx + 0.5) / samples)
                    dy = radius - (y + (sy + 0.5) / samples)
                    if dx * dx + dy * dy <= radius * radius:
                        covered += 1
            line.append(bytes((r, g, b, round(255 * covered / samples ** 2))))
        corner.append(line)
    solid = bytes((r, g, b, 255))
    rows = []
    for y in range(radius):
        left = b"".join(corner[y])
        right = b"".join(reversed(corner[y]))
        rows.append(b"\0" + left + solid * middle[0] + right)  # filter type: none
    flat = b"\0" + solid * width
    rows = rows + [flat] * middle[1] + rows[::-1]

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data)) + kind + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        )

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(b"".join(rows)))
        + chunk(b"IEND", b"")
    )


class App:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.settings = settings_mod.load()
        self.events: "queue.Queue[tuple]" = queue.Queue()
        self.tools: Optional[Tools] = None
        self.job: Optional[Job] = None
        self.worker: Optional[threading.Thread] = None
        self.busy = False
        self.pending_update: Optional[tuple] = None
        # True from the start of a full check until the tool check starts:
        # ClipClaw checks itself first, and the tools wait for that.
        self.tools_after_app_check = False
        self.failed: List[Item] = []
        # Every log line as it came, and its plain-English version (or None).
        # The box shows one or the other; bug reports always get the original.
        self.log_entries: List[Tuple[str, Optional[str]]] = []
        self.item_prefix = ""
        self.looking_up = False
        # The last tool check's result and ClipClaw's own update state,
        # for the flags beside "Show tools and versions".
        self.tool_result: Optional[tools_mod.UpdateResult] = None
        self.tool_check_failed = False
        self.app_newer: Optional[str] = None
        # gallery-dl, you-get and Instaloader as installed, for the tool
        # names next to the links.
        self.extras_installed = set(extras.available())
        self.pixiv_dlg: Optional[tk.Toplevel] = None
        # While a section folds out or away on Windows, the window doesn't
        # repaint until it's finished (see _resize_around).
        self.win_redraw = sys.platform.startswith("win")
        self.resizing = False

        root.title(f"ClipClaw {__version__}")
        self._set_icon()
        root.minsize(660, 640)
        self._build()
        self._apply_option_states()
        self.root.after(POLL_MS, self._poll)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.check_all_updates(manual=False)

    def _set_icon(self) -> None:
        assets = Path(__file__).with_name("assets")
        try:
            # Keep references so Tk doesn't garbage-collect the images.
            self._icons = [tk.PhotoImage(file=str(assets / f"icon-{s}.png")) for s in (256, 48, 32, 16)]
            self.root.iconphoto(True, *self._icons)
        except (tk.TclError, OSError):
            pass

    # ------------------------------------------------------------------ UI

    def _build(self) -> None:
        pad = {"padx": 10, "pady": 4}
        main = ttk.Frame(self.root, padding=10)
        main.pack(fill="both", expand=True)
        main.columnconfigure(0, weight=1)

        # Top bar: the Tools section's button and flags, Check for updates
        # and Guide. The list of tools is tucked away until it's opened.
        top = ttk.Frame(main)
        top.grid(row=0, column=0, sticky="ew", padx=10, pady=(0, 4))
        top.columnconfigure(1, weight=1)
        self.tools_btn = ttk.Button(top, command=self._toggle_tools, width=24)
        self.tools_btn.grid(row=0, column=0, sticky="w")
        flags = ttk.Frame(top)
        flags.grid(row=0, column=1, sticky="w", padx=(10, 0))
        # Red for a tool that's missing, amber for one that's out of date.
        # They wrap instead of widening the window.
        scale = self._ui_scale()
        self.tools_flag_red = ttk.Label(flags, foreground=RED, wraplength=round(150 * scale))
        self.tools_flag_red.pack(side="left")
        self.tools_flag_amber = ttk.Label(flags, foreground=AMBER, wraplength=round(220 * scale))
        self.tools_flag_amber.pack(side="left")
        self.update_btn = ttk.Button(top, text="Check for updates", command=self.check_all_updates)
        self.update_btn.grid(row=0, column=2, sticky="e", padx=(6, 0))
        self.guide_btn = ttk.Button(top, text="Guide", command=self.open_guide)
        self.guide_btn.grid(row=0, column=3, sticky="e", padx=(6, 0))

        tools_box = ttk.LabelFrame(main, text="Tools", padding=8)
        tools_box.grid(row=1, column=0, sticky="ew", **pad)
        tools_box.columnconfigure(1, weight=1)
        ttk.Label(tools_box, text="ClipClaw", width=11).grid(row=0, column=0, sticky="w")
        self.app_label = ttk.Label(tools_box, text=f"{__version__}  (Checking...)", foreground=GREY, wraplength=1)
        self.app_label.grid(row=0, column=1, sticky="w")
        self.tool_labels = {}
        for i, name in enumerate(tools_mod.SHOWN_TOOLS, 1):
            ttk.Label(tools_box, text=name, width=11).grid(row=i, column=0, sticky="w")
            # Wraps to the width the window already has (see _wrap_tool_labels),
            # so a long error never widens the window.
            lbl = ttk.Label(tools_box, text="Checking...", foreground=GREY, wraplength=1)
            lbl.grid(row=i, column=1, sticky="w")
            self.tool_labels[name] = lbl

        self.tools_box = tools_box
        self.main = main
        self.tools_shown = True
        self.adv_shown = True

        # URLs
        url_box = ttk.LabelFrame(main, text="Video links (one per line)", padding=8)
        url_box.grid(row=2, column=0, sticky="ew", **pad)
        url_box.columnconfigure(0, weight=1)
        # The links box and, beside it, which tool each link goes to. The
        # two share the 80 characters the links box used to have on its
        # own, so the window is no wider.
        self.url_text = tk.Text(url_box, height=3, width=80 - ROUTE_CHARS - 1, wrap="none", undo=True)
        self.url_text.grid(row=0, column=0, sticky="ew")
        self.route_text = tk.Text(
            url_box, height=3, width=ROUTE_CHARS, wrap="none", foreground=GREY, background=url_box_bg(self.root),
            borderwidth=0, highlightthickness=0, takefocus=0, cursor="arrow", state="disabled",
        )
        self.route_text.grid(row=0, column=1, sticky="ns", padx=(4, 0))
        self.url_text.configure(yscrollcommand=lambda first, last: self.route_text.yview_moveto(first))
        self.url_text.bind("<<Modified>>", self._on_links_changed, add="+")
        ttk.Button(url_box, text="Paste", command=self._paste).grid(row=0, column=2, sticky="n", padx=(6, 0))

        # Output folder
        out_box = ttk.LabelFrame(main, text="Save to", padding=8)
        out_box.grid(row=3, column=0, sticky="ew", **pad)
        out_box.columnconfigure(0, weight=1)
        self.out_var = tk.StringVar(value=self.settings.output_dir)
        ttk.Entry(out_box, textvariable=self.out_var).grid(row=0, column=0, sticky="ew")
        ttk.Button(out_box, text="Browse...", command=self._browse).grid(row=0, column=1, padx=(6, 0))
        ttk.Button(out_box, text="Open", command=self._open_folder).grid(row=0, column=2, padx=(6, 0))

        # Options
        opt_box = ttk.LabelFrame(main, text="Options", padding=8)
        opt_box.grid(row=4, column=0, sticky="ew", **pad)
        self.convert_var = tk.BooleanVar(value=self.settings.convert_1080p50)
        self.quality_var = tk.StringVar(value=self.settings.quality)
        self.vertical_var = tk.StringVar(value=self.settings.vertical)
        self.gpu_var = tk.BooleanVar(value=self.settings.gpu_encode)
        self.audio_var = tk.BooleanVar(value=self.settings.audio_only)
        self.audio_format_var = tk.StringVar(value=self.settings.audio_format)
        self.playlists_var = tk.BooleanVar(value=self.settings.playlists)

        self.convert_cb = ttk.Checkbutton(
            opt_box,
            text="Convert to 1080p50 (MP4)",
            variable=self.convert_var,
            command=self._on_option_change,
        )
        self.convert_cb.grid(row=0, column=0, columnspan=3, sticky="w")

        ttk.Label(opt_box, text="Vertical videos:").grid(row=1, column=0, sticky="w", padx=(22, 8))
        self.rotate_rb = ttk.Radiobutton(
            opt_box, text="Rotate to fill the frame", value=VERTICAL_ROTATE,
            variable=self.vertical_var, command=self._on_option_change,
        )
        self.rotate_rb.grid(row=1, column=1, sticky="w")
        self.pillar_rb = ttk.Radiobutton(
            opt_box, text="Pillarbox (black bars)", value=VERTICAL_PILLARBOX,
            variable=self.vertical_var, command=self._on_option_change,
        )
        self.pillar_rb.grid(row=1, column=2, sticky="w", padx=(10, 0))
        self.gpu_cb = ttk.Checkbutton(
            opt_box,
            text="Use the graphics card when it can (faster)",
            variable=self.gpu_var,
            command=self._on_option_change,
        )
        self.gpu_cb.grid(row=2, column=0, columnspan=3, sticky="w", padx=(22, 0))

        ttk.Label(opt_box, text="Without conversion:").grid(row=3, column=0, sticky="w", pady=(6, 0))
        self.best_rb = ttk.Radiobutton(
            opt_box, text="Highest quality available", value=QUALITY_BEST,
            variable=self.quality_var, command=self._on_option_change,
        )
        self.best_rb.grid(row=3, column=1, sticky="w", pady=(6, 0))
        self.mp4_rb = ttk.Radiobutton(
            opt_box, text="Highest available MP4", value=QUALITY_MP4,
            variable=self.quality_var, command=self._on_option_change,
        )
        self.mp4_rb.grid(row=3, column=2, sticky="w", padx=(10, 0), pady=(6, 0))

        ttk.Checkbutton(
            opt_box, text="Audio only:", variable=self.audio_var, command=self._on_option_change,
        ).grid(row=4, column=0, sticky="w", pady=(6, 0))
        self.mp3_rb = ttk.Radiobutton(
            opt_box, text="MP3", value=AUDIO_MP3,
            variable=self.audio_format_var, command=self._on_option_change,
        )
        self.mp3_rb.grid(row=4, column=1, sticky="w", pady=(6, 0))
        self.m4a_rb = ttk.Radiobutton(
            opt_box, text="M4A (AAC)", value=AUDIO_M4A,
            variable=self.audio_format_var, command=self._on_option_change,
        )
        self.m4a_rb.grid(row=4, column=2, sticky="w", padx=(10, 0), pady=(6, 0))

        # Live streams. The tick box is off every time the app opens, like
        # "Only part of the video"; its choices below are remembered. They
        # fold out only while it's ticked. They sit in the same grid
        # columns as the options above, and the two hints wrap to the
        # width those options already take, so folding them out only
        # makes the window taller: nothing above moves and it never gets
        # wider.
        self.live_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            opt_box, text="Live stream", variable=self.live_var, command=self._toggle_live,
        ).grid(row=5, column=0, sticky="w", pady=(6, 0))
        live_hint = ttk.Label(
            opt_box, text="Records until it ends or you press Stop recording.", foreground=GREY,
            wraplength=1,
        )
        live_hint.grid(row=5, column=1, columnspan=2, sticky="w", pady=(6, 0))
        self.live_start_var = tk.StringVar(value=LIVE_START if self.settings.live_from_start else LIVE_NOW)
        self.live_wait_var = tk.BooleanVar(value=self.settings.live_wait)
        self.live_convert_var = tk.BooleanVar(value=self.settings.live_convert)
        start_label = ttk.Label(opt_box, text="Start recording:")
        start_label.grid(row=6, column=0, sticky="w", padx=(22, 4), pady=(4, 0))
        from_now = ttk.Radiobutton(
            opt_box, text="From now", value=LIVE_NOW, variable=self.live_start_var,
            command=self._on_option_change,
        )
        from_now.grid(row=6, column=1, sticky="w", pady=(4, 0))
        from_start = ttk.Radiobutton(
            opt_box, text="From the start", value=LIVE_START, variable=self.live_start_var,
            command=self._on_option_change,
        )
        from_start.grid(row=6, column=2, sticky="w", padx=(10, 0), pady=(4, 0))
        wait_cb = ttk.Checkbutton(
            opt_box, text="Wait until it starts (checks every 30 seconds)",
            variable=self.live_wait_var, command=self._on_option_change,
        )
        wait_cb.grid(row=7, column=0, columnspan=3, sticky="w", padx=(22, 0), pady=(4, 0))
        convert_cb = ttk.Checkbutton(
            opt_box, text="Convert with ffmpeg when it ends", variable=self.live_convert_var,
            command=self._on_option_change,
        )
        convert_cb.grid(row=8, column=0, columnspan=3, sticky="w", padx=(22, 0), pady=(4, 0))
        # "Split into blocks of [10] minutes", in a frame of its own so
        # the box sits right after the words.
        self.live_split_var = tk.BooleanVar(value=self.settings.live_split)
        self.live_minutes_var = tk.StringVar(value=str(self.settings.live_split_minutes))
        split_row = ttk.Frame(opt_box)
        split_row.grid(row=9, column=0, columnspan=3, sticky="w", padx=(22, 0), pady=(4, 0))
        ttk.Checkbutton(
            split_row, text="Split into blocks of", variable=self.live_split_var,
            command=self._on_option_change,
        ).pack(side="left")
        self.live_minutes_box = ttk.Spinbox(
            split_row, from_=1, to=LIVE_SPLIT_MAX_MINUTES, increment=1, width=4,
            textvariable=self.live_minutes_var, command=self._on_option_change,
        )
        self.live_minutes_box.pack(side="left", padx=(4, 4))
        self.live_minutes_box.bind("<FocusOut>", lambda e: self._on_option_change())
        self.live_minutes_box.bind("<Return>", lambda e: self._on_option_change())
        ttk.Label(split_row, text="minutes").pack(side="left")
        self.live_mp4_var = tk.BooleanVar(value=self.settings.live_mp4)
        self.live_mp4_cb = ttk.Checkbutton(
            opt_box, text="Save the blocks as MP4", variable=self.live_mp4_var,
            command=self._on_option_change,
        )
        self.live_mp4_cb.grid(row=10, column=0, columnspan=3, sticky="w", padx=(44, 0), pady=(4, 0))
        self.live_join_var = tk.BooleanVar(value=self.settings.live_join)
        self.live_join_cb = ttk.Checkbutton(
            opt_box, text="Also join the blocks into one file when it ends", variable=self.live_join_var,
            command=self._on_option_change,
        )
        self.live_join_cb.grid(row=11, column=0, columnspan=3, sticky="w", padx=(44, 0), pady=(4, 0))
        self.leftovers_btn = ttk.Button(
            opt_box, text="Convert leftover recordings", command=self.convert_leftovers,
        )
        self.leftovers_btn.grid(row=12, column=0, columnspan=3, sticky="w", padx=(22, 0), pady=(6, 0))
        live_note = ttk.Label(
            opt_box,
            text="Saved as MPEG-TS (.ts), which plays even if the recording stops early. Converting "
            "follows the options above: a 1080p50 MP4, an MP3 or M4A, or else an MP4 with the "
            "streams copied as they are. Blocks start on a keyframe, so they can run a few seconds "
            "over or under, and they line up end to end in an editor with nothing missing or "
            "repeated. MP4 blocks are copied, not re-encoded. Joining copies the finished blocks "
            "into one more file, also without re-encoding, and keeps the blocks. Convert leftover "
            "recordings converts the recordings in the Save to folder that stopped before they were "
            "converted.",
            foreground=GREY,
            wraplength=1,
        )
        live_note.grid(row=13, column=0, columnspan=3, sticky="w", padx=(22, 0), pady=(4, 0))
        self.live_opts = [start_label, from_now, from_start, wait_cb, convert_cb, split_row,
                          self.live_mp4_cb, self.live_join_cb, self.leftovers_btn, live_note]
        for w in self.live_opts:
            w.grid_remove()
        self.live_hint, self.live_note = live_hint, live_note

        # Everything below here is tucked away until "Advanced options"
        # is opened, so the window starts small. It sits in a frame of its
        # own, with its own columns, so its wider boxes never move the
        # options above. The Options box always keeps room for its width
        # (see _fit_options), so opening it only makes the
        # window taller: it never gets wider and nothing above moves.
        adv_bar = ttk.Frame(opt_box)
        adv_bar.grid(row=14, column=0, columnspan=3, sticky="w", pady=(8, 0))
        self.adv_btn = ttk.Button(adv_bar, command=self._toggle_advanced, width=24)
        self.adv_btn.pack(side="left")
        self.adv_summary = ttk.Label(adv_bar, foreground="#666")
        self.adv_summary.pack(side="left", padx=(10, 0))
        adv = ttk.Frame(opt_box)
        adv.grid(row=15, column=0, columnspan=3, sticky="w")
        self.adv_frame = adv
        # Never hidden, no height: holds the Options box at the width
        # Advanced options needs, even while it's closed.
        self.adv_room = ttk.Frame(opt_box, width=1, height=1)
        self.adv_room.grid(row=16, column=0, columnspan=3, sticky="w")
        # Any spare width goes to the last column, so the first two stay
        # as narrow as their own widgets.
        opt_box.columnconfigure(2, weight=1)

        # Audio language
        ttk.Label(adv, text="Audio language:").grid(row=0, column=0, sticky="w", pady=(6, 0))
        self.audio_lang_var = tk.StringVar()
        self.audio_lang_box = ttk.Combobox(
            adv, textvariable=self.audio_lang_var, state="readonly", width=30, height=16,
        )
        self.audio_lang_box.grid(row=0, column=1, sticky="w", pady=(6, 0))
        self.audio_lang_box.bind("<<ComboboxSelected>>", lambda e: self._on_option_change())
        self.lookup_btn = ttk.Button(
            adv, text="Find this video's languages", command=self.find_languages, state="disabled",
        )
        self.lookup_btn.grid(row=0, column=2, sticky="w", padx=(10, 0), pady=(6, 0))

        # Burned-in subtitles
        self.burn_var = tk.BooleanVar(value=self.settings.burn_subs)
        self.burn_cb = ttk.Checkbutton(
            adv, text="Burn in subtitles:", variable=self.burn_var, command=self._on_option_change,
        )
        self.burn_cb.grid(row=1, column=0, sticky="w", pady=(6, 0))
        self.subs_lang_var = tk.StringVar()
        self.subs_lang_box = ttk.Combobox(
            adv, textvariable=self.subs_lang_var, state="readonly", width=30, height=16,
        )
        self.subs_lang_box.grid(row=1, column=1, sticky="w", pady=(6, 0))
        self.subs_lang_box.bind("<<ComboboxSelected>>", lambda e: self._on_option_change())
        self.subs_auto_var = tk.BooleanVar(value=self.settings.subs_auto)
        self.subs_auto_cb = ttk.Checkbutton(
            adv, text="Use auto-generated captions if needed", variable=self.subs_auto_var,
            command=self._on_option_change,
        )
        self.subs_auto_cb.grid(row=1, column=2, sticky="w", padx=(10, 0), pady=(6, 0))
        self.audio_choices: Dict[str, str] = {}
        self.subs_choices: Dict[str, str] = {}
        self._fill_languages(None)

        ttk.Checkbutton(
            adv,
            text="Download whole playlists and channels",
            variable=self.playlists_var,
            command=self._on_option_change,
        ).grid(row=2, column=0, columnspan=3, sticky="w", pady=(6, 0))

        # Send links to the downloader that suits them (see router.py).
        self.other_var = tk.BooleanVar(value=self.settings.other_downloaders)
        self.other_cb = ttk.Checkbutton(
            adv,
            text="Use gallery-dl, you-get and Instaloader when they suit a link better",
            variable=self.other_var,
            command=self._on_other_change,
        )
        self.other_cb.grid(row=3, column=0, columnspan=3, sticky="w", pady=(6, 0))

        # Off every time the app opens, like "Only part of the video". The
        # browser picked last time is remembered.
        self.cookies_on_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            adv, text="Use cookies from:", variable=self.cookies_on_var,
            command=self._apply_option_states,
        ).grid(row=4, column=0, sticky="w", pady=(6, 0))
        browsers = [b for b in COOKIE_BROWSERS if b != "safari" or paths.system() == "macos"]
        self.cookie_names = {b.capitalize(): b for b in browsers}
        current = self.settings.cookies_browser
        self.cookies_var = tk.StringVar(value=(current if current in browsers else "firefox").capitalize())
        self.cookies_box = ttk.Combobox(
            adv, textvariable=self.cookies_var, state="readonly", width=30,
            values=list(self.cookie_names),
        )
        self.cookies_box.grid(row=4, column=1, sticky="w", pady=(6, 0))
        self.cookies_box.bind("<<ComboboxSelected>>", lambda e: self._on_option_change())
        ttk.Label(
            adv,
            text="For age-restricted or members-only videos. Sign in to the site in that browser "
            "first. Firefox works best.",
            foreground="#666",
            wraplength=340,
        ).grid(row=4, column=2, sticky="w", padx=(10, 0), pady=(6, 0))

        # Pixiv: gallery-dl needs a sign-in from Pixiv's phone app (see
        # pixiv.py). The note wraps to the width the cookies hint already
        # takes, so signing in or out never widens the window.
        ttk.Label(adv, text="Pixiv:").grid(row=5, column=0, sticky="w", pady=(6, 0))
        self.pixiv_btn = ttk.Button(adv, text=PIXIV_SIGN_IN, command=self.open_pixiv_sign_in, width=24)
        self.pixiv_btn.grid(row=5, column=1, sticky="w", pady=(6, 0))
        self.pixiv_note = ttk.Label(adv, foreground="#666", wraplength=340)
        self.pixiv_note.grid(row=5, column=2, sticky="w", padx=(10, 0), pady=(6, 0))
        self._show_pixiv_state()

        section = ttk.Frame(adv)
        section.grid(row=6, column=0, columnspan=3, sticky="w", pady=(8, 0))
        # Off every time the app opens, so a clip setting from last time
        # never cuts a download short by surprise.
        self.section_var = tk.BooleanVar(value=False)
        self.section_cb = ttk.Checkbutton(
            section, text="Only part of the video, from", variable=self.section_var,
            command=self._apply_option_states,
        )
        self.section_cb.pack(side="left")
        self.start_var = tk.StringVar()
        self.end_var = tk.StringVar()
        self.start_entry = ttk.Entry(section, textvariable=self.start_var, width=9)
        self.start_entry.pack(side="left", padx=(6, 6))
        ttk.Label(section, text="to").pack(side="left")
        self.end_entry = ttk.Entry(section, textvariable=self.end_var, width=9)
        self.end_entry.pack(side="left", padx=(6, 6))
        ttk.Label(
            section, text="(m:ss or h:mm:ss)", foreground="#666"
        ).pack(side="left")
        self.opt_box = opt_box
        self._fit_options(opt_box)
        opt_box.bind("<Configure>", lambda e: self._fit_options(opt_box), add="+")
        self._show_advanced(self.settings.show_advanced, resize=False, force=True)
        self._show_tools_box(self.settings.show_tools, resize=False, force=True)

        # Actions and progress
        act = ttk.Frame(main)
        act.grid(row=5, column=0, sticky="ew", padx=10, pady=(8, 4))
        act.columnconfigure(2, weight=1)
        self.download_btn = self._make_download_button(act)
        self.download_btn.grid(row=0, column=0, sticky="nsw")
        # Cancel sits on top of Retry failed. Together they fill exactly the
        # Download button's height: both rows share the space evenly, and
        # whichever side is taller sets the height for the other.
        stack = ttk.Frame(act)
        stack.grid(row=0, column=1, sticky="ns", padx=(10, 0))
        stack.rowconfigure((0, 1), weight=1, uniform="stack")
        stack.columnconfigure(0, weight=1)
        ttk.Style(self.root).configure("Stack.TButton", padding=(8, 0))
        self.cancel_btn = ttk.Button(
            stack, text="Cancel", style="Stack.TButton", command=self.cancel, state="disabled"
        )
        self.cancel_btn.grid(row=0, column=0, sticky="nsew", pady=(0, 1))
        self.retry_btn = ttk.Button(
            stack, text="Retry failed", style="Stack.TButton", command=self.retry_failed, state="disabled",
            width=16,  # room for "Retry failed (99)", so the bar beside it never jumps
        )
        self.retry_btn.grid(row=1, column=0, sticky="nsew", pady=(1, 0))
        self.progress = ttk.Progressbar(act, mode="determinate", maximum=100)
        self.progress.grid(row=0, column=2, sticky="ew", padx=(10, 0))
        self.status_var = tk.StringVar(value="Updating tools...")
        ttk.Label(main, textvariable=self.status_var).grid(row=6, column=0, sticky="w", padx=10)

        # Log
        log_box = ttk.Frame(main)
        log_box.grid(row=7, column=0, sticky="nsew", **pad)
        main.rowconfigure(7, weight=1)
        log_box.columnconfigure(0, weight=1)
        log_box.rowconfigure(0, weight=1)
        self.log_text = tk.Text(log_box, height=6, state="disabled", wrap="word", font="TkFixedFont")
        self.log_text.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(log_box, command=self.log_text.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.log_text["yscrollcommand"] = scroll.set

        # Bottom bar
        bottom = ttk.Frame(main)
        bottom.grid(row=8, column=0, sticky="ew", padx=10, pady=(2, 0))
        ttk.Button(bottom, text="Bugs / feature requests", command=self.open_feedback).pack(side="right")
        self.raw_log_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            bottom, text="Show yt-dlp's own messages", variable=self.raw_log_var, command=self._redraw_log,
        ).pack(side="left")

    def _toggle_advanced(self) -> None:
        self._show_advanced(not self.adv_shown)
        self.settings.show_advanced = self.adv_shown
        self._save_settings()

    def _toggle_live(self) -> None:
        """Fold the live stream choices out or back in."""
        show = self.live_var.get()

        def change() -> None:
            for w in self.live_opts:
                if show:
                    w.grid()
                else:
                    w.grid_remove()
            # Inside the change, so the greyed-out choices and wrapped
            # hints are in place before the window repaints.
            self._apply_option_states()

        self._resize_around(change, show, True)

    @staticmethod
    def _grid_columns(box, skip, least=(0, 0, 0)) -> List[int]:
        """How wide each of the box's three grid columns has to be for its
        widgets, leaving out the ones in skip, and at least as wide as
        least. Worked out from the widgets rather than from the grid
        itself, which would count the skipped widgets too, so they could
        never shrink back."""
        cols = list(least)
        spans = []
        for w in box.grid_slaves():
            if w in skip:
                continue
            info = w.grid_info()
            col, span = int(info["column"]), int(info["columnspan"])
            pad = info["padx"]
            pad = pad if isinstance(pad, (tuple, list)) else str(pad).split()
            padx = [int(float(str(v))) for v in pad] or [0]
            need = w.winfo_reqwidth() + padx[0] + padx[-1]
            if span == 1 and col < 3:
                cols[col] = max(cols[col], need)
            else:
                spans.append((col, span, need))
        for col, span, need in spans:
            short = need - sum(cols[col:col + span])
            if short > 0:
                cols[min(col + span, 3) - 1] += short
        return cols

    def _fit_options(self, box) -> None:
        """Keep the Options box the same width and its columns in the same
        place whatever is folded out.

        Advanced options has its own columns. Its first column and the
        first column above are made the same width, so the second
        columns start in the same place (both measured from their own
        widgets, hidden or not). The third column above stays as close
        as its own widgets allow, even though the advanced drop-downs
        are wider. The Options box always keeps room for the whole
        section, open or closed. The live stream hints and the "On: ..." summary wrap to
        the width that's left, so they never widen the window either."""
        live = {self.live_hint, self.live_note, *self.live_opts}
        others = live | {self.adv_frame, self.adv_room, self.adv_summary.master}
        upper = self._grid_columns(box, others)
        lower = self._grid_columns(self.adv_frame, set())
        least = (max(upper[0], lower[0]), 0, 0)
        for grid in (box, self.adv_frame):
            if _px(grid.grid_columnconfigure(0, "minsize")) != least[0]:
                grid.grid_columnconfigure(0, minsize=least[0])
        # Measures the section even while it's hidden.
        self.adv_frame.update_idletasks()
        room = self.adv_frame.winfo_reqwidth()
        if _px(self.adv_room.cget("width")) != room:
            self.adv_room.configure(width=room)
        cols = self._grid_columns(box, live | {self.adv_frame, self.adv_summary.master}, least)
        total = sum(cols)
        # A few pixels spare: a label can be a little wider than its
        # wraplength.
        wraps = (
            (self.live_hint, cols[1] + cols[2] - 6),
            (self.live_note, total - 22 - 6),
            (self.adv_summary, total - self.adv_btn.winfo_reqwidth() - 10 - 6),
        )
        for label, width in wraps:
            width = max(width, 120)
            if _px(label.cget("wraplength")) != width:
                label.configure(wraplength=width)
        self._wrap_tool_labels()

    def _toggle_tools(self) -> None:
        self._show_tools_box(not self.tools_shown)
        self.settings.show_tools = self.tools_shown
        self._save_settings()

    def _show_advanced(self, show: bool, resize: bool = True, force: bool = False) -> None:
        """Open or close Advanced options."""
        if show == self.adv_shown and not force:
            return

        def change() -> None:
            if show:
                self.adv_frame.grid()
            else:
                self.adv_frame.grid_remove()
            self.adv_shown = show
            self.adv_btn.configure(text=ADV_HIDE if show else ADV_SHOW)
            self._update_advanced_summary()

        self._resize_around(change, show, resize)

    def _show_tools_box(self, show: bool, resize: bool = True, force: bool = False) -> None:
        """Open or close the list of tools and their versions."""
        if show == self.tools_shown and not force:
            return

        def change() -> None:
            if show:
                self._wrap_tool_labels()
                self.tools_box.grid()
            else:
                self.tools_box.grid_remove()
            self.tools_shown = show
            self.tools_btn.configure(text=TOOLS_HIDE if show else TOOLS_SHOW)
            self._update_tools_flags()

        self._resize_around(change, show, resize)

    def _resize_around(self, change, show: bool, resize: bool) -> None:
        """Run change(), which shows or hides a section, and grow or shrink
        the window by the section's height, even after it has been
        resized by hand (Tk stops fitting the window to its contents then).

        On Windows every widget is a window of its own, and Windows
        repaints each one as soon as it moves. Showing a section lays
        everything out again inside the old window size first, and only
        then does the window grow, so painted as it happened you'd see
        widgets squashed together, drawn twice or cut off. So on Windows
        the window stops repainting first (WM_SETREDRAW), and everything
        happens in this one call: the change, the new window size, the
        layout at that size and then one repaint of the whole window.
        Nothing is left for later, so the screen goes from the old
        picture to the new one with nothing in between."""
        if not resize:
            change()
            return
        if self.resizing:
            # A click that came in while settling below: do it next.
            self.root.after_idle(lambda: self._resize_around(change, show, resize))
            return
        frozen = self._freeze_redraw()
        self.resizing = True
        try:
            self.root.update_idletasks()
            before = self.main.winfo_reqheight()
            # Measured before the change: while the window has never been
            # resized, Tk refits it to its contents by itself.
            width, height = self.root.winfo_width(), self.root.winfo_height()
            change()
            self.root.update_idletasks()
            diff = self.main.winfo_reqheight() - before
            if width <= 1:
                return  # not on screen yet: Tk sizes it to fit when it is
            new_height = height + diff
            if show:
                # Not past the bottom of the screen; leave room for a taskbar.
                room = self.root.winfo_screenheight() - self.root.winfo_y() - 60
                new_height = max(height, min(new_height, room))
            # Wider too, if the section needs it.
            width = max(width, self.root.winfo_reqwidth())
            self.root.geometry(f"{width}x{max(new_height, 300)}")
            if frozen:
                self._settle()
        finally:
            self.resizing = False
            if frozen:
                self._thaw_redraw()

    def _settle(self) -> None:
        """Resize the window now and lay everything out at the new size,
        instead of leaving both for the main loop. Tk resizes the window
        when it next goes idle, then queues a ConfigureNotify event that
        only the main loop would hand to the layout."""
        self.root.update_idletasks()
        self._window_events()
        self.root.update_idletasks()

    def _window_events(self) -> None:
        """Handle the window events Tk has queued (sizes, repaints), and no
        timers or file events."""
        flags = _tkinter.WINDOW_EVENTS | _tkinter.DONT_WAIT
        for _ in range(200):
            if not self.root.tk.dooneevent(flags):
                break

    def _freeze_redraw(self) -> bool:
        """On Windows, stop the window repainting. The screen keeps showing
        the old picture until _thaw_redraw. True if it froze."""
        if not self.win_redraw:
            return False
        try:
            set_redraw(self.root.winfo_id(), False)
        except Exception:
            return False
        return True

    def _thaw_redraw(self) -> None:
        """Let the window repaint again, and repaint all of it at once."""
        try:
            set_redraw(self.root.winfo_id(), True)
            # Sends every widget its WM_PAINT now. Tk turns each into an
            # Expose event; handling them here and drawing straight away
            # puts the whole new picture on screen in one go.
            repaint(int(self.root.wm_frame(), 16))
            self._window_events()
            self.root.update_idletasks()
        except Exception:
            pass

    def _update_tools_flags(self) -> None:
        """While the tools are hidden, flag any that are missing (red) or
        out of date (amber), so a problem never hides behind the button."""
        red, amber = [], []
        if not self.tools_shown:
            missing, stale = [], []
            if self.tool_check_failed:
                red.append("Tool check failed")
            elif self.tool_result:
                for name in tools_mod.SHOWN_TOOLS:
                    st = self.tool_result.tools.get(name)
                    if st and st.state == "off":
                        continue
                    if not st or not st.path:
                        missing.append(name)
                    elif st.state == "error":
                        stale.append(name)
            every = len([n for n in tools_mod.SHOWN_TOOLS
                         if not (self.tool_result and getattr(self.tool_result.tools.get(n), "state", "") == "off")])
            if missing:
                red.append("Tools missing" if len(missing) == every else f"{_and(missing)} missing")
            if stale:
                amber.append("Tools couldn't update" if len(stale) == every else f"{_and(stale)} couldn't update")
            if self.app_newer:
                amber.append(f"ClipClaw {self.app_newer} available")
        self.tools_flag_red.configure(text=", ".join(red))
        self.tools_flag_amber.configure(text=", ".join(amber))
        self.tools_flag_amber.pack_configure(padx=(10, 0) if red and amber else 0)

    def _update_advanced_summary(self) -> None:
        """While Advanced options is closed, say which of them are on, so
        nothing hidden changes a download by surprise."""
        if self.adv_shown:
            self.adv_summary.configure(text="")
            return
        on = []
        lang = self.audio_choices.get(self.audio_lang_var.get(), "")
        if lang:
            on.append(f"{subtitles.LANGUAGES.get(lang.split('-')[0].lower(), lang)} audio")
        live = self.live_var.get()
        if self.burn_var.get() and not self.audio_var.get() and not live:
            code = self.subs_choices.get(self.subs_lang_var.get(), "")
            on.append(f"{subtitles.LANGUAGES.get(code.split('-')[0].lower(), code)} subtitles burned in")
        if self.playlists_var.get():
            on.append("whole playlists")
        if self.cookies_on_var.get():
            on.append(f"cookies from {self.cookies_var.get()}")
        if self.section_var.get() and not live:
            on.append("only part of the video")
        self.adv_summary.configure(text="On: " + ", ".join(on) if on else "")

    def open_guide(self) -> None:
        guide.open_guide(self.root)

    def _make_download_button(self, parent: tk.Widget) -> ttk.Button:
        """A big, coloured Download button, so it's the first thing you see."""
        base = tkfont.nametofont("TkDefaultFont")
        size = abs(int(base.cget("size"))) or 10
        self._download_font = tkfont.Font(
            family=base.cget("family"), size=size + 5, weight="bold"
        )
        style = ttk.Style(self.root)
        if paths.system() == "macos":
            style.configure("Download.TButton", font=self._download_font, padding=(30, 10))
            # default="active" draws it as the blue default button.
            return ttk.Button(
                parent, text="Download", style="Download.TButton", command=self.start_download,
                state="disabled", default="active", width=14,
            )
        # Elsewhere the button is drawn from rounded pictures, one per state,
        # so its corners match the other buttons instead of being square.
        radius = max(3, round(4 * self._ui_scale()))
        self._download_images = {
            state: tk.PhotoImage(master=self.root, data=_rounded_png(colour, radius))
            for state, colour in (
                ("normal", DOWNLOAD_BG),
                ("active", DOWNLOAD_BG_ACTIVE),
                ("pressed", DOWNLOAD_BG_PRESSED),
                ("disabled", DOWNLOAD_BG_OFF),
            )
        }
        imgs = self._download_images
        if "Download.border" not in style.element_names():
            style.element_create(
                "Download.border", "image", imgs["normal"],
                ("disabled", imgs["disabled"]),
                ("pressed", imgs["pressed"]),
                ("active", imgs["active"]),
                # As small as the old picture, so the big middle (see
                # _rounded_png) doesn't make the button bigger.
                border=radius, sticky="nsew", width=radius * 2 + 2, height=radius * 2 + 2,
            )
        style.layout("Download.TButton", [
            ("Download.border", {"sticky": "nsew", "children": [
                ("Button.padding", {"sticky": "nsew", "children": [
                    ("Button.label", {"sticky": "nsew"}),
                ]}),
            ]}),
        ])
        style.configure(
            "Download.TButton", font=self._download_font, foreground="white",
            padding=(40, 10), anchor="center",
        )
        style.map("Download.TButton", foreground=[("disabled", "#eef1f5")])
        return ttk.Button(
            parent, text="Download", style="Download.TButton", command=self.start_download,
            state="disabled", cursor="hand2", takefocus=False,
        )

    def _ui_scale(self) -> float:
        """1.0 at 96 dpi, 1.5 at 144 dpi, and so on."""
        try:
            return max(1.0, float(self.root.tk.call("tk", "scaling")) * 72 / 96)
        except (tk.TclError, ValueError):
            return 1.0

    def _enable_download(self, on: bool) -> None:
        self.download_btn.configure(state="normal" if on else "disabled")

    def _fill_languages(self, found: Optional[Languages]) -> None:
        """Fill the two language lists. Languages the looked-up video has
        come first; the common ones follow."""
        audio_found = found.audio if found else []
        subs_found = found.subs if found else []
        auto_found = [c for c in (found.auto if found else []) if c not in subs_found]
        original = found.original if found else None

        def choices(first: Optional[str], have: List[str], auto: List[str], current: str) -> Dict[str, str]:
            out: Dict[str, str] = {}
            if first:
                out[first] = ""
            for code in have:
                extra = ", original" if code == original else ""
                out[f"{subtitles.language_name(code)}{extra}, in this video"] = code
            # YouTube translates its captions into 100+ languages. Only
            # list the common ones.
            for code in auto:
                if code.split("-")[0].lower() in subtitles.LANGUAGES:
                    out[f"{subtitles.language_name(code)}, auto, in this video"] = code
            taken = set(out.values())
            if current and current not in taken and current not in subtitles.LANGUAGES:
                out[subtitles.language_name(current)] = current
            for code, name in sorted(subtitles.LANGUAGES.items(), key=lambda kv: kv[1]):
                if code not in taken:
                    out[f"{name} ({code})"] = code
            return out

        self.audio_choices = choices(ORIGINAL_AUDIO, audio_found, [], self.settings.audio_lang)
        self.subs_choices = choices(None, subs_found, auto_found, self.settings.subs_lang)
        for box, var, options, current in (
            (self.audio_lang_box, self.audio_lang_var, self.audio_choices, self.settings.audio_lang),
            (self.subs_lang_box, self.subs_lang_var, self.subs_choices, self.settings.subs_lang),
        ):
            box.configure(values=list(options))
            label = next((k for k, v in options.items() if v == current), next(iter(options)))
            var.set(label)

    def _apply_option_states(self) -> None:
        if hasattr(self, "adv_summary"):
            self._update_advanced_summary()
        audio = self.audio_var.get()
        converting = self.convert_var.get() and not audio

        def enable(widgets, on: bool) -> None:
            for w in widgets:
                w.state(["!disabled"] if on else ["disabled"])

        # Live streams have no subtitles to burn in and can't be cut.
        live = self.live_var.get()
        burning = self.burn_var.get() and not audio and not live
        enable([self.convert_cb], not audio)
        enable([self.burn_cb], not audio and not live)
        enable([self.rotate_rb, self.pillar_rb], converting)
        enable([self.gpu_cb], converting or burning)
        enable([self.subs_auto_cb], burning)
        enable([self.best_rb, self.mp4_rb], not audio and not self.convert_var.get())
        enable([self.mp3_rb, self.m4a_rb], audio)
        enable([self.section_cb], not live)
        enable([self.live_minutes_box, self.live_mp4_cb, self.live_join_cb], self.live_split_var.get())
        enable([self.start_entry, self.end_entry], self.section_var.get() and not live)
        # "readonly" keeps the box a drop-down list when it's enabled.
        self.cookies_box.state(["!disabled", "readonly"] if self.cookies_on_var.get() else ["disabled"])
        self.subs_lang_box.state(["!disabled", "readonly"] if burning else ["disabled"])
        self._show_routes()

    def _on_other_change(self) -> None:
        """Ticking it fetches gallery-dl, you-get and Instaloader if they
        aren't there yet."""
        self._on_option_change()
        if self.other_var.get() and not self.busy and len(self.extras_installed) < len(extras.EXTRA_TOOLS):
            self.update_tools()

    def _on_links_changed(self, event=None) -> None:
        self.url_text.edit_modified(False)
        self._show_routes()

    def link_routes(self) -> List[str]:
        """What goes next to each line of the links box (see router.label)."""
        live = self.live_var.get() if hasattr(self, "live_var") else False
        enabled = self.other_var.get() if hasattr(self, "other_var") else True
        shown = []
        for line in self.url_text.get("1.0", "end-1c").split("\n"):
            url = line.strip()
            steps = router.chain(url, enabled, self.extras_installed, live) if url else []
            shown.append(router.label(steps) if url else "")
        return shown

    def _show_routes(self) -> None:
        if not hasattr(self, "route_text"):
            return
        text = "\n".join(self.link_routes())
        if self.route_text.get("1.0", "end-1c") == text:
            return
        self.route_text.configure(state="normal")
        self.route_text.delete("1.0", "end")
        self.route_text.insert("1.0", text)
        self.route_text.configure(state="disabled")
        self.route_text.yview_moveto(self.url_text.yview()[0])

    def _wrap_tool_labels(self) -> None:
        """Wrap the tool versions and messages to the width the boxes
        below already ask for. Worked out from those boxes alone, never
        from the Tools box or the window, which can be wider than they
        ask to be (the window's minimum size), so the list can only ever
        make the window taller."""
        if not hasattr(self, "opt_box"):
            return
        self.root.update_idletasks()
        names = max(w.winfo_reqwidth() for w in self.tools_box.grid_slaves(column=0))
        room = max(self.opt_box.winfo_reqwidth(), self.url_text.master.winfo_reqwidth())
        # The Tools box's padding and frame, and a few pixels spare: a
        # label can be a little wider than its wraplength.
        width = max(room - names - 2 * 8 - 16, 120)
        for lbl in [self.app_label, *self.tool_labels.values()]:
            if _px(lbl.cget("wraplength")) != width:
                lbl.configure(wraplength=width)

    def _on_option_change(self) -> None:
        self._apply_option_states()
        self._save_settings()

    def _save_settings(self) -> None:
        self.settings.output_dir = self.out_var.get().strip() or str(paths.default_download_dir())
        self.settings.convert_1080p50 = self.convert_var.get()
        self.settings.quality = self.quality_var.get()
        self.settings.vertical = self.vertical_var.get()
        self.settings.gpu_encode = self.gpu_var.get()
        self.settings.audio_only = self.audio_var.get()
        self.settings.audio_format = self.audio_format_var.get()
        self.settings.playlists = self.playlists_var.get()
        self.settings.other_downloaders = self.other_var.get()
        self.settings.cookies_browser = self.cookie_names.get(self.cookies_var.get(), "")
        self.settings.audio_lang = self.audio_choices.get(self.audio_lang_var.get(), self.settings.audio_lang)
        self.settings.burn_subs = self.burn_var.get()
        self.settings.subs_lang = self.subs_choices.get(self.subs_lang_var.get(), self.settings.subs_lang)
        self.settings.subs_auto = self.subs_auto_var.get()
        self.settings.live_from_start = self.live_start_var.get() == LIVE_START
        self.settings.live_wait = self.live_wait_var.get()
        self.settings.live_convert = self.live_convert_var.get()
        self.settings.live_split = self.live_split_var.get()
        self.settings.live_mp4 = self.live_mp4_var.get()
        self.settings.live_join = self.live_join_var.get()
        try:
            minutes = int(self.live_minutes_var.get().strip())
        except ValueError:
            minutes = 0
        if 1 <= minutes <= LIVE_SPLIT_MAX_MINUTES:
            self.settings.live_split_minutes = minutes
        elif self.live_minutes_var.get() != str(self.settings.live_split_minutes):
            # Not a number of minutes ClipClaw can use: back to the last good one.
            self.live_minutes_var.set(str(self.settings.live_split_minutes))
        try:
            settings_mod.save(self.settings)
        except OSError as exc:
            self._log(f"Could not save settings: {exc}")

    # -------------------------------------------------------------- helpers

    def _log(self, msg: str) -> None:
        entry = (msg, friendly.describe(msg))
        self.log_entries.append(entry)
        self.log_text.configure(state="normal")
        self.log_text.insert("end", self._shown(entry) + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _shown(self, entry: Tuple[str, Optional[str]]) -> str:
        raw, plain = entry
        return raw if self.raw_log_var.get() or not plain else plain

    def _redraw_log(self) -> None:
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.insert("end", "".join(self._shown(e) + "\n" for e in self.log_entries))
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _raw_log(self) -> str:
        return "".join(raw + "\n" for raw, _ in self.log_entries)

    def _paste(self) -> None:
        try:
            text = self.root.clipboard_get()
        except tk.TclError:
            return
        current = self.url_text.get("1.0", "end").strip()
        self.url_text.insert("end", ("\n" if current else "") + text.strip())

    def _browse(self) -> None:
        folder = filedialog.askdirectory(initialdir=self.out_var.get() or str(Path.home()))
        if folder:
            self.out_var.set(folder)
            self._save_settings()

    def _open_folder(self) -> None:
        folder = Path(self.out_var.get()).expanduser()
        if not folder.is_dir():
            return
        sysname = paths.system()
        if sysname == "windows":
            os.startfile(str(folder))  # type: ignore[attr-defined]
        elif sysname == "macos":
            subprocess.Popen(["open", str(folder)])
        else:
            subprocess.Popen(["xdg-open", str(folder)])

    def _set_busy(self, busy: bool) -> None:
        self.busy = busy
        if not busy and self.pending_update:
            # Wait until the tool check or a download has finished.
            self.root.after(200, self._offer_app_update)
        ready = self.tools is not None
        self._enable_download(ready and not busy)
        if not self.looking_up:
            self.lookup_btn.configure(state="normal" if ready else "disabled")
        self.cancel_btn.configure(state="normal" if busy and self.job else "disabled")
        if not busy:
            self.cancel_btn.configure(text=CANCEL)
        self.update_btn.configure(state="disabled" if busy else "normal")
        if hasattr(self, "leftovers_btn"):
            self.leftovers_btn.configure(state="normal" if ready and not busy else "disabled")
        can_retry = bool(self.failed) and ready and not busy
        self.retry_btn.configure(
            state="normal" if can_retry else "disabled",
            text=f"Retry failed ({len(self.failed)})" if self.failed else "Retry failed",
        )

    # ------------------------------------------------------------ feedback

    def open_feedback(self) -> None:
        dlg = tk.Toplevel(self.root)
        dlg.title("Bugs / feature requests")
        dlg.transient(self.root)
        dlg.minsize(420, 300)
        frame = ttk.Frame(dlg, padding=14)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(2, weight=1)

        kind = tk.StringVar(value="bug")
        kinds = ttk.Frame(frame)
        kinds.grid(row=0, column=0, sticky="w")
        ttk.Radiobutton(kinds, text="Bug", value="bug", variable=kind).pack(side="left")
        ttk.Radiobutton(kinds, text="Feature request", value="feature", variable=kind).pack(side="left", padx=(12, 0))

        ttk.Label(
            frame,
            text="What happened, or what would you like? Include the video link if it's about a download.",
            wraplength=440,
        ).grid(row=1, column=0, sticky="w", pady=(8, 4))
        text = tk.Text(frame, height=10, wrap="word", undo=True)
        text.grid(row=2, column=0, sticky="nsew")
        text.focus_set()

        name_row = ttk.Frame(frame)
        name_row.grid(row=3, column=0, sticky="ew", pady=(8, 0))

        include_log = tk.BooleanVar(value=True)
        has_log = bool(self._raw_log().strip())
        log_cb = ttk.Checkbutton(
            frame,
            text="Include the log of this session (video links and file names)",
            variable=include_log,
        )
        log_cb.grid(row=4, column=0, sticky="w", pady=(6, 0))
        if not has_log:
            log_cb.state(["disabled"])
        name_row.columnconfigure(1, weight=1)
        ttk.Label(name_row, text="Your name (optional):").grid(row=0, column=0, sticky="w")
        name_var = tk.StringVar(value=self.settings.feedback_name)
        ttk.Entry(name_row, textvariable=name_var).grid(row=0, column=1, sticky="ew", padx=(8, 0))
        ttk.Label(
            frame,
            text=(
                "Only the developer can read your report. The title and your name are public."
                if feedback.REPORT_PUBLIC_KEY
                else "Reports are public, and they include your username. Don't add other personal info."
            ),
            wraplength=440,
            foreground="#9a3412",
        ).grid(row=6, column=0, sticky="w", pady=(6, 0))
        ttk.Label(
            frame,
            text=f"Sent with: {feedback.system_info()}",
            foreground="#666",
            wraplength=440,
        ).grid(row=5, column=0, sticky="w", pady=(6, 0))

        buttons = ttk.Frame(frame)
        buttons.grid(row=7, column=0, sticky="e", pady=(10, 0))
        send_btn = ttk.Button(buttons, text="Send")
        cancel_btn = ttk.Button(buttons, text="Cancel", command=dlg.destroy)
        cancel_btn.pack(side="right")
        send_btn.pack(side="right", padx=(0, 8))

        def done(error: Optional[str]) -> None:
            if not dlg.winfo_exists():
                return
            if error:
                send_btn.configure(state="normal", text="Send")
                messagebox.showerror("ClipClaw", f"Couldn't send your message: {error}", parent=dlg)
            else:
                messagebox.showinfo("ClipClaw", "Thanks! Your message was sent.", parent=dlg)
                dlg.destroy()

        def send() -> None:
            body = text.get("1.0", "end").strip()
            if not body:
                messagebox.showinfo("ClipClaw", "Type a message first.", parent=dlg)
                return
            send_btn.configure(state="disabled", text="Sending...")
            chosen = kind.get()
            # yt-dlp's original lines, not the plain-English ones: they're
            # what's needed to track a problem down.
            log = self._raw_log() if include_log.get() else ""
            name = name_var.get().strip()
            if name != self.settings.feedback_name:
                self.settings.feedback_name = name
                self._save_settings()

            # Tk may only be touched from the main thread, so the worker
            # reports back through the event queue.
            def work() -> None:
                try:
                    feedback.send(kind=chosen, text=body, name=name, log=log)
                    err = None
                except Exception as exc:
                    err = str(exc) or exc.__class__.__name__
                self.events.put(("feedback_done", done, err))

            threading.Thread(target=work, daemon=True).start()

        send_btn.configure(command=send)
        dlg.bind("<Escape>", lambda e: dlg.destroy())

    # ----------------------------------------------------- Pixiv sign-in

    def _show_pixiv_state(self) -> None:
        name = pixiv.signed_in()
        if name is None:
            self.pixiv_note.configure(text="Not signed in. Pixiv links need this once.")
        elif name:
            self.pixiv_note.configure(text=f"Signed in as {name}.")
        else:
            self.pixiv_note.configure(text="Signed in.")

    def open_pixiv_sign_in(self) -> None:
        """The Sign in to Pixiv window (see pixiv.py for how it works)."""
        if self.pixiv_dlg is not None and self.pixiv_dlg.winfo_exists():
            self.pixiv_dlg.lift()
            return
        dlg = tk.Toplevel(self.root)
        self.pixiv_dlg = dlg
        dlg.title("Sign in to Pixiv")
        dlg.transient(self.root)
        frame = ttk.Frame(dlg, padding=14)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(0, weight=1)
        wrap = 470
        # Windows: the browser hands the code straight to ClipClaw.
        auto = pixiv.register_handler()
        state = {"verifier": None, "clip": None, "busy": False}
        try:
            # Whatever was on the clipboard before doesn't count.
            state["clip"] = self.root.clipboard_get()
        except tk.TclError:
            pass

        ttk.Label(
            frame, wraplength=wrap,
            text="gallery-dl can only read Pixiv with a sign-in from Pixiv's phone app. You do this once. "
            "ClipClaw keeps the sign-in on this computer and uses it for Pixiv links only. "
            "It never sees your password.",
        ).grid(row=0, column=0, sticky="w")
        steps = (
            "1. Press Open Pixiv sign-in. Your browser opens Pixiv's sign-in page.\n"
            "2. Sign in with your Pixiv account.\n"
        )
        if auto:
            steps += (
                "3. Your browser asks whether to open a program for the pixiv link. It may call it "
                "Python or pythonw. Allow it, and ClipClaw finishes by itself."
            )
        else:
            steps += "3. Copy the sign-in code, as below."
        ttk.Label(frame, text=steps, wraplength=wrap, justify="left").grid(row=1, column=0, sticky="w", pady=(10, 0))
        open_btn = ttk.Button(frame, text="Open Pixiv sign-in")
        open_btn.grid(row=2, column=0, sticky="w", pady=(10, 0))

        manual = (
            "If nothing happens after you sign in and the page stays blank, copy the code by hand:\n"
            if auto else "Copying the code:\n"
        ) + (
            "a. Before you sign in, press F12 to open the browser's developer tools, and pick Network.\n"
            "b. Sign in. When the page goes blank, find the last line starting with callback?state= "
            "in the Network list.\n"
            "c. Right-click it and pick Copy, then Copy URL (Chrome, Edge) or Copy Value, then Copy URL "
            "(Firefox). ClipClaw picks it up from the clipboard by itself.\n"
            "The code only works for about 30 seconds, so be quick. If it runs out, press Open Pixiv "
            "sign-in and start again."
        )
        ttk.Label(frame, text=manual, wraplength=wrap, justify="left", foreground="#444").grid(
            row=3, column=0, sticky="w", pady=(12, 0)
        )
        paste_row = ttk.Frame(frame)
        paste_row.grid(row=4, column=0, sticky="ew", pady=(8, 0))
        paste_row.columnconfigure(1, weight=1)
        ttk.Label(paste_row, text="Or paste it here:").grid(row=0, column=0, sticky="w")
        code_var = tk.StringVar()
        ttk.Entry(paste_row, textvariable=code_var).grid(row=0, column=1, sticky="ew", padx=(8, 0))
        finish_btn = ttk.Button(paste_row, text="Finish")
        finish_btn.grid(row=0, column=2, padx=(8, 0))

        status = ttk.Label(frame, wraplength=wrap)
        status.grid(row=5, column=0, sticky="w", pady=(10, 0))
        buttons = ttk.Frame(frame)
        buttons.grid(row=6, column=0, sticky="e", pady=(10, 0))
        sign_out_btn = ttk.Button(buttons, text="Sign out")
        ttk.Button(buttons, text="Close", command=lambda: close()).pack(side="right")

        def say(text: str, colour: str = GREY) -> None:
            if dlg.winfo_exists():
                status.configure(text=text, foreground=colour)

        def show_signed_in() -> None:
            name = pixiv.signed_in()
            if name is None:
                sign_out_btn.pack_forget()
                say("Not signed in yet.")
            else:
                sign_out_btn.pack(side="right", padx=(0, 8))
                say(f"Signed in{' as ' + name if name else ''}. Pixiv links will work now.", GREEN)

        def open_page() -> None:
            url, state["verifier"] = pixiv.login_url()
            webbrowser.open(url)
            say("Waiting for you to sign in in your browser...")

        def finish(code: Optional[str]) -> None:
            if state["busy"]:
                return
            if not code:
                say("That doesn't look like a sign-in code. Copy the whole callback?state= address.", RED)
                return
            verifier = state["verifier"]
            if not verifier:
                say("Press Open Pixiv sign-in first. The code only works with the page ClipClaw opens.", RED)
                return
            state["busy"] = True
            say("Signing in...")

            def work() -> None:
                try:
                    token, name = pixiv.exchange(code, verifier)
                    pixiv.save(token, name)
                    error = None
                except pixiv.SignInError as exc:
                    error = str(exc)
                except OSError as exc:
                    error = f"Couldn't save the sign-in: {exc}"
                self.events.put(("call", done, error))

            threading.Thread(target=work, daemon=True).start()

        def done(error: Optional[str]) -> None:
            state["busy"] = False
            self._show_pixiv_state()
            if error:
                say(error, RED)
                return
            # A code works once: a fresh page is needed to sign in again.
            state["verifier"] = None
            name = pixiv.signed_in()
            self._log(f"Signed in to Pixiv{' as ' + name if name else ''}.")
            show_signed_in()

        def sign_out() -> None:
            pixiv.sign_out()
            self._show_pixiv_state()
            self._log("Signed out of Pixiv.")
            show_signed_in()

        def watch() -> None:
            """Every half second: did the browser hand over a code, or is
            one on the clipboard?"""
            if not dlg.winfo_exists():
                return
            code = pixiv.take_callback() if auto else None
            if code is None and state["verifier"] and not state["busy"]:
                try:
                    clip = self.root.clipboard_get()
                except tk.TclError:
                    clip = None
                if clip and clip != state["clip"]:
                    state["clip"] = clip
                    if "code=" in clip:
                        code = pixiv.parse_code(clip)
                        if code:
                            code_var.set(clip.strip())
            if code:
                finish(code)
            dlg.after(500, watch)

        def close() -> None:
            pixiv.unregister_handler()
            self.pixiv_dlg = None
            dlg.destroy()

        open_btn.configure(command=open_page)
        finish_btn.configure(command=lambda: finish(pixiv.parse_code(code_var.get())))
        sign_out_btn.configure(command=sign_out)
        dlg.protocol("WM_DELETE_WINDOW", close)
        dlg.bind("<Escape>", lambda e: close())
        show_signed_in()
        dlg.after(500, watch)

    # ----------------------------------------------------- ClipClaw update

    def check_all_updates(self, manual: bool = True) -> None:
        """At start and from the Check for updates button: ClipClaw itself
        first, then the tools. The tool check waits until the ClipClaw check
        is done and any update offer is answered, so an update that restarts
        ClipClaw never cuts a tool download short."""
        self.tools_after_app_check = True
        self._set_busy(True)
        self.status_var.set("Checking for a new ClipClaw...")
        self.progress.configure(mode="indeterminate")
        self.progress.start(12)
        for lbl in self.tool_labels.values():
            lbl.configure(text="Waiting...", foreground=GREY)
        self.check_for_app_update(manual=manual)

    def _continue_to_tools(self) -> None:
        """Start the tool check, once, after ClipClaw's own check."""
        if not self.tools_after_app_check:
            return
        self.tools_after_app_check = False
        self.update_tools()

    def check_for_app_update(self, manual: bool = False) -> None:
        self.app_label.configure(text=f"{__version__}  (Checking...)", foreground=GREY)
        self.app_newer = None
        self._update_tools_flags()

        def work() -> None:
            self.events.put(("app_status", selfupdate.status(), manual))

        threading.Thread(target=work, daemon=True).start()

    def _show_app_status(self, result: tuple, manual: bool) -> None:
        state, version, wheel = result
        texts = {
            "newer": (f"{__version__}  ({version} available)", AMBER),
            "current": (f"{__version__}  (Up to date)", GREEN),
            "error": (f"{__version__}  (Couldn't check. Are you offline?)", AMBER),
            "off": (f"{__version__}  (Update check turned off)", GREY),
        }
        text, colour = texts.get(state, texts["error"])
        self.app_label.configure(text=text, foreground=colour)
        self.app_newer = version if state == "newer" and version else None
        self._update_tools_flags()
        if manual and state == "current":
            self._log(f"ClipClaw {__version__} is the newest version.")
        elif manual and state == "error":
            self._log("Couldn't check for a new ClipClaw. Check your connection and try again.")
        if state == "newer" and version and wheel:
            # Offered straight away during a full check (the tools wait for
            # the answer), otherwise once a download has finished.
            self.pending_update = (version, wheel)
            self._offer_app_update()
        else:
            self._continue_to_tools()

    def _offer_app_update(self) -> None:
        # A full check holds the buttons while it asks; anything else that
        # keeps ClipClaw busy (a download) is never interrupted.
        if not self.pending_update or (self.busy and not self.tools_after_app_check):
            return
        version, wheel = self.pending_update
        self.pending_update = None

        dlg = tk.Toplevel(self.root)
        dlg.title("ClipClaw update")
        dlg.transient(self.root)
        dlg.resizable(False, False)
        frame = ttk.Frame(dlg, padding=16)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text=f"ClipClaw {version} is available.", font="TkHeadingFont").pack(anchor="w")
        ttk.Label(frame, text=f"You have version {__version__}.").pack(anchor="w", pady=(4, 0))
        if selfupdate.update_method() == "installer":
            note = "Updating closes ClipClaw and reinstalls it in a new window."
        else:
            note = "Updating installs the new version and restarts ClipClaw."
        ttk.Label(frame, text=note, foreground="#555").pack(anchor="w", pady=(8, 12))
        buttons = ttk.Frame(frame)
        buttons.pack(anchor="e")

        def update() -> None:
            dlg.destroy()
            self._run_app_update(version, wheel)

        def stay() -> None:
            dlg.destroy()
            self._continue_to_tools()

        ttk.Button(buttons, text=f"Stay on {__version__}", command=stay).pack(side="right")
        ttk.Button(buttons, text="Update", command=update).pack(side="right", padx=(0, 8))
        dlg.bind("<Escape>", lambda e: stay())
        dlg.protocol("WM_DELETE_WINDOW", stay)
        dlg.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - dlg.winfo_width()) // 2
        y = self.root.winfo_rooty() + 120
        dlg.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        dlg.grab_set()

    def _run_app_update(self, version: str, wheel: str) -> None:
        if selfupdate.update_method() == "installer":
            try:
                selfupdate.launch_windows_installer(version, wheel)
            except Exception as exc:
                messagebox.showerror("ClipClaw", f"Could not start the installer: {exc}")
                self._continue_to_tools()
                return
            self._on_close()
            return

        self._set_busy(True)
        self.status_var.set(f"Updating ClipClaw to {version}...")
        self.progress.configure(mode="indeterminate")
        self.progress.start(12)

        def work() -> None:
            try:
                selfupdate.pip_upgrade(wheel, log=lambda m: self.events.put(("log", m)))
                self.events.put(("app_updated", version, None))
            except Exception as exc:
                self.events.put(("app_updated", version, str(exc)))

        threading.Thread(target=work, daemon=True).start()

    def _after_app_update(self, version: str, error: Optional[str]) -> None:
        self.progress.stop()
        self.progress.configure(mode="determinate", value=0)
        self._set_busy(False)
        if error:
            self.status_var.set("Update failed")
            self._log(error)
            messagebox.showerror("ClipClaw", error)
            self._continue_to_tools()
            return
        self.status_var.set(f"Updated to {version}")
        if messagebox.askyesno("ClipClaw", f"ClipClaw {version} is installed. Restart now to use it?"):
            self._save_settings()
            self.root.destroy()
            selfupdate.restart()
            return
        self._continue_to_tools()

    # ---------------------------------------------------------- tool update

    def update_tools(self) -> None:
        self._set_busy(True)
        self.status_var.set("Checking for tool updates...")
        self.progress.configure(mode="indeterminate")
        self.progress.start(12)
        for lbl in self.tool_labels.values():
            lbl.configure(text="Checking...", foreground=GREY)
        self.tool_result = None
        self.tool_check_failed = False
        self._update_tools_flags()
        enabled = self.other_var.get()

        def work() -> None:
            def prog(label: str, done: int, total: int) -> None:
                self.events.put(("tool_progress", label, done, total))

            try:
                result = tools_mod.update_all(
                    log=lambda m: self.events.put(("log", m)), progress=prog, extras_enabled=enabled,
                )
                self.events.put(("tools_done", result))
            except Exception as exc:  # defensive: never leave the UI stuck
                self.events.put(("log", f"Tool update failed: {exc}"))
                self.events.put(("tools_done", None))

        threading.Thread(target=work, daemon=True).start()

    def _show_tools(self, result: Optional[tools_mod.UpdateResult]) -> None:
        try:
            self._show_tool_labels(result)
        finally:
            # Whatever happens above, find the tools and free the buttons.
            self.tools = find_tools()
            self.extras_installed = set(self.tools.extras) if self.tools else set(extras.available())
            self._show_routes()
            self.progress.stop()
            self.progress.configure(mode="determinate", value=0)
            if self.tools:
                self.status_var.set("Ready")
            else:
                self.status_var.set("yt-dlp, ffmpeg or ffprobe is missing. Check your connection and try again.")
            self._set_busy(False)

    def _show_tool_labels(self, result: Optional[tools_mod.UpdateResult]) -> None:
        colours = {"ok": GREEN, "updated": GREEN, "system": AMBER, "error": AMBER, "missing": RED, "off": GREY}
        self.tool_result = result
        self.tool_check_failed = result is None
        self._update_tools_flags()
        if result:
            for name, lbl in self.tool_labels.items():
                st = result.tools.get(name)
                if not st:
                    lbl.configure(text="Unknown", foreground=RED)
                    continue
                text = f"{st.version or 'version unknown'}  ({st.message})" if st.path else st.message
                if st.state == "off" and st.version:
                    text = f"{st.version}  ({st.message})"
                # An error with no copy to fall back on means the tool is missing.
                colour = colours.get(st.state, "#000") if st.path or st.state == "off" else RED
                lbl.configure(text=text, foreground=colour)

    # ------------------------------------------------------------- download

    def start_download(self) -> None:
        urls = [u.strip() for u in self.url_text.get("1.0", "end").splitlines() if u.strip()]
        if not urls:
            messagebox.showinfo("ClipClaw", "Paste a video link first.")
            return
        self._run_items([(u, True) for u in urls])

    def retry_failed(self) -> None:
        """Put only the links that failed back in the box and download them again."""
        if not self.failed:
            return
        items = self.failed
        self.url_text.delete("1.0", "end")
        self.url_text.insert("1.0", "\n".join(url for url, _ in items))
        self._run_items(items)

    def _run_items(self, items: List[Item]) -> None:
        if not self.tools or self.busy:
            return
        live = self.live_var.get()
        section = None
        if self.section_var.get() and not live:
            try:
                section = parse_section(self.start_var.get(), self.end_var.get())
            except ValueError as exc:
                messagebox.showerror("ClipClaw", str(exc))
                return
            if section is None:
                messagebox.showerror(
                    "ClipClaw", "Type a start time, an end time or both, or untick Only part of the video."
                )
                return
        self._save_settings()
        snapshot = settings_mod.Settings(**vars(self.settings))
        if not self.cookies_on_var.get():
            snapshot.cookies_browser = ""
        self.job = Job(
            self.tools,
            snapshot,
            log=lambda m: self.events.put(("log", m)),
            progress=lambda label, pct: self.events.put(("progress", label, pct)),
            section=section,
            live=live,
            recording=lambda on: self.events.put(("recording", on)),
        )
        self.failed = []
        self._set_busy(True)
        self.progress.configure(value=0)
        job = self.job

        def work() -> None:
            done: List[Path] = []
            failed: List[Item] = []
            todo: List[Item] = []
            cancelled = False
            # Split playlists into one link per video first, so "video 3
            # of 12" is right and each video can fail and be retried on
            # its own.
            for i, (url, expand) in enumerate(items, 1):
                if not (expand and snapshot.playlists):
                    todo.append((url, False))
                    continue
                self.events.put(("status", f"Reading link {i} of {len(items)}..."))
                try:
                    todo += job.expand(url)
                except Cancelled:
                    cancelled = True
                    break
                except Exception as exc:
                    failed.append((url, True))
                    self.events.put(("log", f"Failed: {exc}"))
            if not cancelled:
                for i, (url, whole) in enumerate(todo, 1):
                    prefix = f"[{i}/{len(todo)}] " if len(todo) > 1 else ""
                    self.events.put(("item", prefix))
                    self.events.put(("status", f"{prefix}Starting..."))
                    try:
                        done += job.run(url, whole_playlist=whole)
                    except Cancelled:
                        cancelled = True
                        break
                    except Exception as exc:
                        # A playlist downloaded in one go goes back as
                        # the playlist link, to be read again on retry.
                        failed.append((url, whole))
                        self.events.put(("log", f"Failed: {exc}"))
                    if job.stopped:
                        # Stop recording keeps this recording and skips
                        # the rest of the batch, like Cancel.
                        break
            if cancelled:
                self.events.put(("log", "Cancelled."))
            self.events.put(("download_done", done, failed, job.stopped))

        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()

    def convert_leftovers(self) -> None:
        """Convert the live recordings left in the Save to folder: ones
        that stopped partway and were never converted (see
        Job.convert_leftovers). Asks first, since each recording is
        deleted once its converted copy is saved."""
        if not self.tools or self.busy:
            return
        self._save_settings()
        out_dir = Path(self.settings.output_dir).expanduser()
        self.status_var.set("Looking for leftover recordings...")
        self.root.update_idletasks()
        blocks, whole = find_leftovers(out_dir, self.tools.ffprobe)
        self.status_var.set("")
        names = [f"{base.name} ({len(raw)} block{'s' if len(raw) != 1 else ''})" for base, raw in blocks.items()]
        names += [p.name for p in whole]
        if not names:
            messagebox.showinfo("ClipClaw", f"No leftover recordings in {out_dir}.")
            return
        shown = "\n".join(names[:8])
        if len(names) > 8:
            shown += f"\n...and {len(names) - 8} more"
        s = self.settings
        if s.live_convert and s.audio_only:
            how = f"save their sound as {'M4A' if s.audio_format == AUDIO_M4A else 'MP3'}"
        elif s.live_convert and s.convert_1080p50:
            how = "convert them to 1080p50 MP4s"
        else:
            how = "copy them into MP4s without re-encoding"
        if not messagebox.askyesno(
            "ClipClaw",
            f"Found in {out_dir}:\n\n{shown}\n\nClipClaw will {how}. Each recording is deleted "
            "once its converted copy is saved. Go ahead?",
        ):
            return
        snapshot = settings_mod.Settings(**vars(self.settings))
        self.job = Job(
            self.tools,
            snapshot,
            log=lambda m: self.events.put(("log", m)),
            progress=lambda label, pct: self.events.put(("progress", label, pct)),
            live=True,
        )
        self.failed = []
        self._set_busy(True)
        self.progress.configure(value=0)
        job = self.job

        def work() -> None:
            done: List[Path] = []
            try:
                done = job.convert_leftovers()
            except Cancelled:
                self.events.put(("log", "Cancelled."))
            except Exception as exc:
                self.events.put(("log", f"Failed: {exc}"))
            self.events.put(("download_done", done, [], False))

        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()

    def find_languages(self) -> None:
        """Ask yt-dlp which audio and subtitle languages the first link has,
        and put those at the top of the lists."""
        urls = [u.strip() for u in self.url_text.get("1.0", "end").splitlines() if u.strip()]
        if not urls:
            messagebox.showinfo("ClipClaw", "Paste a video link first.")
            return
        if not self.tools or self.looking_up:
            return
        url = router.tidy_url(urls[0])
        snapshot = settings_mod.Settings(**vars(self.settings))
        if not self.cookies_on_var.get():
            snapshot.cookies_browser = ""
        tools = self.tools
        self.looking_up = True
        self.lookup_btn.configure(state="disabled", text="Looking...")
        self._log(f"Finding the audio and subtitle languages of {url}")

        def work() -> None:
            try:
                self.events.put(("languages", url, find_languages(tools, url, snapshot), None))
            except Exception as exc:
                self.events.put(("languages", url, None, str(exc) or exc.__class__.__name__))

        threading.Thread(target=work, daemon=True).start()

    def _show_languages(self, url: str, found: Optional[Languages], error: Optional[str]) -> None:
        self.looking_up = False
        self.lookup_btn.configure(
            text="Find this video's languages", state="normal" if self.tools else "disabled",
        )
        if error or not found:
            self._log(f"Couldn't read the languages: {error}")
            return
        self._fill_languages(found)

        def names(codes: List[str]) -> str:
            return ", ".join(
                subtitles.language_name(c) + (", original" if c == found.original else "") for c in codes
            )

        if not found.audio:
            self._log("The site doesn't say which language the audio is.")
        elif len(found.audio) == 1:
            self._log(f"Only one audio track: {names(found.audio)}.")
        else:
            self._log(f"Audio tracks: {names(found.audio)}.")
        auto = [c for c in found.auto if c not in found.subs]
        if found.subs:
            self._log(f"Subtitles: {names(found.subs)}.")
        if auto:
            self._log(f"Auto-generated captions in {len(auto)} languages.")
        if not found.subs and not auto:
            self._log("No subtitles for this video.")
        if found.audio or found.subs or auto:
            self._log("These are now at the top of the language lists.")

    def cancel(self) -> None:
        if self.job and self.job.recording:
            # Ends the recording and keeps it (and converts it, if ticked).
            threading.Thread(target=self.job.stop_recording, daemon=True).start()
            self.status_var.set("Stopping the recording...")
            return
        if self.job:
            # Stopping the processes can take a moment on Windows
            # (taskkill), so keep the window responsive.
            threading.Thread(target=self.job.cancel, daemon=True).start()
            self.status_var.set("Cancelling...")

    # ------------------------------------------------------------ event loop

    def _poll(self) -> None:
        """Handle the worker threads' events, then check again shortly.

        The next check is booked even if handling an event fails. Otherwise
        one unexpected error would stop the window from ever hearing about
        downloads or updates again, and it would look frozen.
        """
        try:
            while True:
                try:
                    event = self.events.get_nowait()
                except queue.Empty:
                    break
                try:
                    self._handle_event(event)
                except Exception as exc:  # keep the window alive
                    try:
                        self._log(f"ClipClaw hit an unexpected error: {exc.__class__.__name__}: {exc}")
                    except Exception:
                        pass
        finally:
            try:
                self.root.after(POLL_MS, self._poll)
            except tk.TclError:
                pass  # the window was closed while handling an event

    def _handle_event(self, event: tuple) -> None:
        kind = event[0]
        if kind == "log":
            self._log(event[1])
        elif kind == "status":
            self.status_var.set(event[1])
        elif kind == "item":
            self.item_prefix = event[1]
        elif kind == "progress":
            _, label, pct = event
            if pct is None:
                # Length unknown: show the time done, no percentage.
                self.status_var.set(f"{self.item_prefix}{label}")
            else:
                self.progress.configure(value=pct)
                self.status_var.set(f"{self.item_prefix}{label}  {pct:.0f}%")
        elif kind == "recording":
            # A live recording started or ended: Cancel becomes Stop
            # recording, and the bar moves without a percentage.
            on = event[1]
            if self.busy:
                self.cancel_btn.configure(text=STOP_RECORDING if on else CANCEL)
            if on:
                self.progress.configure(mode="indeterminate")
                self.progress.start(12)
            else:
                self.progress.stop()
                self.progress.configure(mode="determinate", value=0)
        elif kind == "tool_progress":
            _, label, done, total = event
            mb = done / 1_048_576
            if total:
                self.status_var.set(f"Downloading {label}: {mb:.1f} of {total / 1_048_576:.1f} MB")
            else:
                self.status_var.set(f"Downloading {label}: {mb:.1f} MB")
        elif kind == "tools_done":
            self._show_tools(event[1])
        elif kind == "app_status":
            self._show_app_status(event[1], event[2])
        elif kind == "app_updated":
            self._after_app_update(event[1], event[2])
        elif kind == "languages":
            _, url, found, error = event
            self._show_languages(url, found, error)
        elif kind == "feedback_done":
            _, callback, error = event
            callback(error)
        elif kind == "call":
            # A worker thread's result, handed back to the main thread.
            event[1](*event[2:])
        elif kind == "download_done":
            _, done, failed, stopped = event
            # Free the buttons first, so nothing below can leave them stuck.
            self.failed = failed
            self.item_prefix = ""
            self.job = None
            self._set_busy(False)
            for f in done:
                self._log(f"Saved {f}")
            msg = f"{'Stopped' if stopped else 'Finished'}: {len(done)} saved"
            if failed:
                msg += f", {len(failed)} failed (see log, or press Retry failed)"
            self.status_var.set(msg)

    def _on_close(self) -> None:
        if self.job:
            self.job.cancel()
            # Give the worker a moment to stop and delete its temp folder,
            # so closing mid-download doesn't leave .clipclaw-* folders in
            # the output folder.
            if self.worker and self.worker.is_alive():
                self.status_var.set("Stopping...")
                self.root.update_idletasks()
                self.worker.join(timeout=10)
        self._save_settings()
        pixiv.unregister_handler()
        self.root.destroy()


def url_box_bg(root: tk.Misc) -> str:
    """The background of a ttk frame, so the tool names beside the links
    look like a label rather than a second box."""
    try:
        return ttk.Style(root).lookup("TFrame", "background") or root.cget("background")
    except tk.TclError:
        return root.cget("background")


def _px(value) -> int:
    """A Tk size option as whole pixels; unset counts as 0."""
    try:
        return int(float(str(value)))
    except ValueError:
        return 0


def _and(names: List[str]) -> str:
    """yt-dlp, ffmpeg and deno"""
    if len(names) < 3:
        return " and ".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


WM_SETREDRAW = 0x000B
RDW_INVALIDATE, RDW_ERASE, RDW_ALLCHILDREN, RDW_UPDATENOW, RDW_FRAME = 0x0001, 0x0004, 0x0080, 0x0100, 0x0400


@functools.lru_cache(maxsize=None)
def _user32():
    """user32.dll with argument types set, on a copy of its own so other
    ctypes users see the defaults."""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32")
    user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.SendMessageW.restype = ctypes.c_ssize_t
    user32.RedrawWindow.argtypes = [wintypes.HWND, ctypes.c_void_p, wintypes.HANDLE, wintypes.UINT]
    user32.RedrawWindow.restype = wintypes.BOOL
    return user32


def set_redraw(hwnd: int, on: bool) -> None:
    """Windows only: let a window and the widgets in it repaint, or stop
    them. While stopped, the screen keeps showing what was there."""
    _user32().SendMessageW(hwnd, WM_SETREDRAW, 1 if on else 0, 0)


def repaint(hwnd: int) -> None:
    """Windows only: repaint a window, its frame and every widget in it,
    sending each its WM_PAINT before this returns."""
    flags = RDW_INVALIDATE | RDW_ERASE | RDW_ALLCHILDREN | RDW_UPDATENOW | RDW_FRAME
    _user32().RedrawWindow(hwnd, None, None, flags)


def main() -> None:
    if pixiv.CALLBACK_ARG in sys.argv:
        # The browser handing over a Pixiv sign-in (see pixiv.py).
        raise SystemExit(pixiv.handle_callback(sys.argv))
    if sys.platform.startswith("win"):
        try:
            from ctypes import windll

            windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
        try:
            # Without this the taskbar groups the window under python.exe
            # and shows Python's icon instead of ours.
            from ctypes import windll

            windll.shell32.SetCurrentProcessExplicitAppUserModelID("ClipClaw.ClipClaw")
        except Exception:
            pass
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
