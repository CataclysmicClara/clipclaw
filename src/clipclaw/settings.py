"""Load and save user settings as JSON."""

from __future__ import annotations

import json
import os
from dataclasses import MISSING, asdict, dataclass, fields

from . import paths
from .subtitles import valid_code

QUALITY_BEST = "best"
QUALITY_MP4 = "mp4"
VERTICAL_ROTATE = "rotate"
VERTICAL_PILLARBOX = "pillarbox"
AUDIO_MP3 = "mp3"
AUDIO_M4A = "m4a"

# Live recording blocks: 1 minute to 12 hours.
LIVE_SPLIT_MAX_MINUTES = 720

# Browsers yt-dlp can read cookies from. "" means don't use cookies.
COOKIE_BROWSERS = ("firefox", "chrome", "edge", "brave", "opera", "vivaldi", "chromium", "safari")


@dataclass
class Settings:
    output_dir: str = ""
    convert_1080p50: bool = True
    quality: str = QUALITY_BEST
    vertical: str = VERTICAL_ROTATE
    feedback_name: str = ""
    gpu_encode: bool = True
    audio_only: bool = False
    audio_format: str = AUDIO_MP3
    playlists: bool = False
    cookies_browser: str = ""
    # "" keeps the site's default audio, usually the original language.
    audio_lang: str = ""
    burn_subs: bool = False
    subs_lang: str = "en"
    # Use the site's auto-generated (or auto-translated) captions when there
    # are no proper subtitles in that language.
    subs_auto: bool = True
    # Live streams. The Live stream tick box itself is off every time the
    # app opens, like "Only part of the video"; these choices are kept.
    # Record from the start of the stream instead of from now.
    live_from_start: bool = False
    # Wait for a scheduled stream to start, checking every 30 seconds.
    live_wait: bool = False
    # Convert the MPEG-TS recording with ffmpeg once it ends.
    live_convert: bool = False
    # Save the recording in blocks of this many minutes, which join back
    # with nothing missing or repeated.
    live_split: bool = False
    live_split_minutes: int = 10
    # Save each block as an MP4 (the streams copied, not re-encoded),
    # which editors like EDIUS read more readily than MPEG-TS.
    live_mp4: bool = True
    # Once the blocks are finished (and converted), copy them into one
    # more file as well, without re-encoding. The blocks are kept.
    live_join: bool = False
    # Send links to gallery-dl, you-get or Instaloader when they suit the
    # link better than yt-dlp (see router.py).
    other_downloaders: bool = True
    # Advanced options open or closed in the window.
    show_advanced: bool = False
    # The list of tools and their versions open or closed.
    show_tools: bool = False

    def __post_init__(self) -> None:
        if not self.output_dir:
            self.output_dir = str(paths.default_download_dir())
        if self.quality not in (QUALITY_BEST, QUALITY_MP4):
            self.quality = QUALITY_BEST
        if self.vertical not in (VERTICAL_ROTATE, VERTICAL_PILLARBOX):
            self.vertical = VERTICAL_ROTATE
        if self.audio_format not in (AUDIO_MP3, AUDIO_M4A):
            self.audio_format = AUDIO_MP3
        if self.cookies_browser not in COOKIE_BROWSERS:
            self.cookies_browser = ""
        if self.audio_lang and not valid_code(self.audio_lang):
            self.audio_lang = ""
        if not valid_code(self.subs_lang):
            self.subs_lang = "en"
        if not 1 <= self.live_split_minutes <= LIVE_SPLIT_MAX_MINUTES:
            self.live_split_minutes = 10

    @property
    def converting(self) -> bool:
        """True when downloads get the 1080p50 conversion."""
        return self.convert_1080p50 and not self.audio_only

    @property
    def burning(self) -> bool:
        """True when downloads get subtitles burned into the picture."""
        return self.burn_subs and not self.audio_only


def _file():
    return paths.config_dir() / "settings.json"


def load() -> Settings:
    """The saved settings. A value of the wrong type (a hand-edited or
    damaged file) falls back to its default, so ClipClaw always opens."""
    try:
        raw = json.loads(_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Settings()
    if not isinstance(raw, dict):
        return Settings()
    kept = {}
    for f in fields(Settings):
        if f.name in raw and f.default is not MISSING and type(raw[f.name]) is type(f.default):
            kept[f.name] = raw[f.name]
    return Settings(**kept)


def save(settings: Settings) -> None:
    path = _file()
    path.parent.mkdir(parents=True, exist_ok=True)
    # Write a new file and swap it in, so a crash mid-save can't leave a
    # half-written settings.json.
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(asdict(settings), indent=2), encoding="utf-8")
    os.replace(tmp, path)
