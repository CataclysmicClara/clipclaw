"""Run yt-dlp, then optionally convert the result to 1080p50 and burn in
subtitles with ffmpeg. Live streams are recorded as MPEG-TS and can be
converted once the recording ends."""

from __future__ import annotations

import glob
import io
import json
import os
import re
import signal
import subprocess
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from . import paths, subtitles
from .settings import AUDIO_M4A, QUALITY_MP4, VERTICAL_ROTATE, Settings

OUTPUT_TEMPLATE = "%(title).150B [%(id)s].%(ext)s"
PROGRESS_PREFIX = "RGPROG"
ENTRY_PREFIX = "CLIPCLAW_ENTRY"

# Formats for each mode.
#
# 1080p50: prefer SDR, pick the best stream whose shorter side is at most
# 1080 (so a vertical 1080x1920 clip counts as 1080p), highest frame rate
# first. Downloading 4K only to shrink it wastes time and bandwidth.
FORMAT_CONVERT = "bv*[dynamic_range!*=?HDR][dynamic_range!=?DV]+ba/bv*+ba/b"
SORT_CONVERT = "res:1080,fps"
# Highest quality: yt-dlp's own default, the best video plus the best audio.
FORMAT_BEST = "bv*+ba/b"
# Highest MP4: best H.264/AV1 MP4 video with M4A audio, falling back to any
# format remuxed into MP4.
FORMAT_MP4 = "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b"
# Audio only: the best audio stream. For M4A, prefer one that already is
# M4A so yt-dlp only has to remux it.
FORMAT_AUDIO = "ba/b"
FORMAT_AUDIO_M4A = "ba[ext=m4a]/ba/b"
# Live streams skip AV1 when there's another choice: yt-dlp saves AV1 live
# streams (Twitch offers them) as MP4 instead of MPEG-TS, and an MP4
# whose recording is cut off doesn't play. Unknown codecs are allowed.
NO_AV1 = "[vcodec!^=?av01]"

TARGET_W, TARGET_H, TARGET_FPS = 1920, 1080, 50

# Live streams: with "Wait until it starts", yt-dlp checks this often
# (seconds) whether a scheduled stream has begun.
LIVE_WAIT_SECONDS = 30
# yt-dlp's countdown while it waits, and the line it writes for each file
# it starts. Recordings are found by the second, however they end.
WAIT_COUNTDOWN_RE = re.compile(r"\[wait\] Remaining time until next attempt: *(?P<t>[\d:]+)")
DESTINATION_RE = re.compile(r"\[download\] Destination: (?P<p>.+)$")
# The format part yt-dlp adds to each stream's file before joining them,
# as in "Title [id].f299.mp4". Only after our "[id]", so a title is never cut.
FORMAT_TAG_RE = re.compile(r"(?<=\])\.f[\w-]+$")

PLUGIN_DIR = Path(__file__).with_name("ytdlp_plugins")

Log = Callable[[str], None]
Progress = Callable[[str, Optional[float]], None]  # (stage label, percent 0-100 or None if unknown)


class Cancelled(Exception):
    pass


class CutFailed(RuntimeError):
    """yt-dlp's ffmpeg failed while cutting a clip with a hardware encoder."""


def _no_window() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)


@dataclass
class Tools:
    ytdlp: Path
    ffmpeg: Path
    ffprobe: Path
    deno: Optional[Path] = None


# --------------------------------------------------------------------------
# Sections ("only part of the video")
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Section:
    start: float  # seconds
    end: Optional[float]  # seconds, or None for the end of the video

    def ytdlp_arg(self) -> str:
        end = "inf" if self.end is None else _num(self.end)
        return f"*{_num(self.start)}-{end}"

    def label(self) -> str:
        """For file names, so a clip never replaces the full video or
        another clip. No colons: Windows doesn't allow them."""
        end = "end" if self.end is None else _clock(self.end)
        return f"{_clock(self.start)}-{end}"


def _num(seconds: float) -> str:
    return f"{seconds:g}" if seconds != int(seconds) else str(int(seconds))


def _clock(seconds: float) -> str:
    whole = int(seconds)
    frac = seconds - whole
    h, rest = divmod(whole, 3600)
    m, sec = divmod(rest, 60)
    sec_text = f"{sec + frac:05.2f}".rstrip("0").rstrip(".") if frac else f"{sec:02d}"
    if h:
        return f"{h}h{m:02d}m{sec_text}s"
    return f"{m}m{sec_text}s"


def parse_time(text: str) -> Optional[float]:
    """Turn "90", "1:30", "1:02:03" or "1:30.5" into seconds. Blank gives None.

    Raises ValueError for anything else.
    """
    text = text.strip()
    if not text:
        return None
    parts = text.split(":")
    if len(parts) > 3 or not all(re.fullmatch(r"\d+(\.\d+)?", p) for p in parts):
        raise ValueError(f"\"{text}\" isn't a time. Use seconds, m:ss or h:mm:ss.")
    if any("." in p for p in parts[:-1]) or any(float(p) >= 60 for p in parts[1:]):
        raise ValueError(f"\"{text}\" isn't a time. Use seconds, m:ss or h:mm:ss.")
    seconds = 0.0
    for p in parts:
        seconds = seconds * 60 + float(p)
    return seconds


def parse_section(start_text: str, end_text: str) -> Optional[Section]:
    """Both blank means the whole video (None). Raises ValueError."""
    start = parse_time(start_text)
    end = parse_time(end_text)
    if start is None and end is None:
        return None
    start = start or 0.0
    if end is not None and end <= start:
        raise ValueError("The end time has to be after the start time.")
    return Section(start, end)


# --------------------------------------------------------------------------
# yt-dlp command
# --------------------------------------------------------------------------


def _common_ytdlp_args(tools: Tools, settings: Settings) -> List[str]:
    cmd = [str(tools.ytdlp), "--ignore-config", "--newline", "--no-colors"]
    if tools.deno:
        cmd += ["--js-runtimes", f"deno:{tools.deno}"]
    # Our own extractors (for sites yt-dlp doesn't handle yet) ship as a
    # yt-dlp plugin folder inside this package.
    if PLUGIN_DIR.is_dir():
        cmd += ["--plugin-dirs", str(PLUGIN_DIR)]
    if settings.cookies_browser:
        cmd += ["--cookies-from-browser", settings.cookies_browser]
    return cmd


def build_ytdlp_list_command(tools: Tools, url: str, settings: Settings) -> List[str]:
    """List the videos in a playlist or channel, one ENTRY_PREFIX line each,
    without downloading anything. A single video gives one line."""
    return _common_ytdlp_args(tools, settings) + [
        "--yes-playlist",
        "--flat-playlist",
        "--print",
        f"{ENTRY_PREFIX} %(webpage_url)s",
        "--",
        url,
    ]


def build_ytdlp_info_command(tools: Tools, url: str, settings: Settings) -> List[str]:
    """Ask yt-dlp about one video without downloading it. For a playlist
    link, only its first video."""
    return _common_ytdlp_args(tools, settings) + [
        "--no-playlist",
        "--playlist-items",
        "1",
        "--skip-download",
        "--dump-single-json",
        "--",
        url,
    ]


@dataclass
class Languages:
    """The audio and subtitle languages one video has."""

    audio: List[str]
    original: Optional[str]
    subs: List[str]  # proper subtitles
    auto: List[str]  # auto-generated or auto-translated captions


def parse_languages(info: object) -> Languages:
    if isinstance(info, dict) and info.get("_type") == "playlist":
        entries = [e for e in info.get("entries") or [] if isinstance(e, dict)]
        info = entries[0] if entries else {}
    if not isinstance(info, dict):
        info = {}
    audio: List[str] = []
    original = None
    for f in info.get("formats") or []:
        if not isinstance(f, dict):
            continue
        lang = f.get("language")
        if f.get("acodec") == "none" or not isinstance(lang, str) or not subtitles.valid_code(lang):
            continue
        if lang not in audio:
            audio.append(lang)
        # YouTube marks the original track "original (default)".
        if original is None and "original" in str(f.get("format_note") or "").lower():
            original = lang
    if original in audio:
        audio.remove(original)
        audio.insert(0, original)

    def codes(subs: object) -> List[str]:
        if not isinstance(subs, dict):
            return []
        return [
            c for c in subs
            if isinstance(c, str) and subtitles.valid_code(c) and c != "live_chat" and not c.endswith("-orig")
        ]

    return Languages(audio, original, codes(info.get("subtitles")), codes(info.get("automatic_captions")))


def find_languages(tools: Tools, url: str, settings: Settings, timeout: float = 180) -> Languages:
    """Ask yt-dlp which audio and subtitle languages url has. Raises
    RuntimeError with yt-dlp's error if it can't tell."""
    env = os.environ.copy()
    env["PATH"] = str(tools.ffmpeg.parent) + os.pathsep + env.get("PATH", "")
    env["PYTHONIOENCODING"] = "utf-8"
    try:
        result = subprocess.run(
            build_ytdlp_info_command(tools, url, settings),
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            stdin=subprocess.DEVNULL,
            env=env,
            timeout=timeout,
            creationflags=_no_window(),
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError("yt-dlp took too long to answer") from None
    except OSError as exc:
        raise RuntimeError(f"couldn't start yt-dlp: {exc}") from None
    if result.returncode != 0:
        errors = [line for line in result.stderr.splitlines() if line.startswith("ERROR:")]
        raise RuntimeError(errors[-1] if errors else f"yt-dlp exited with code {result.returncode}")
    try:
        return parse_languages(json.loads(result.stdout))
    except ValueError as exc:
        raise RuntimeError(f"yt-dlp gave an unexpected answer: {exc}") from None


def duration_file(paths_file: Path) -> Path:
    return paths_file.with_name("duration.txt")


def name_file(paths_file: Path) -> Path:
    """The recording's name without an extension, when it's saved in
    blocks: "Title [id]"."""
    return paths_file.with_name("name.txt")


def language_file(paths_file: Path) -> Path:
    """The language of the audio yt-dlp picked, one line per video."""
    return paths_file.with_name("language.txt")


class FfmpegProgress:
    """Reads the key=value lines that ffmpeg's -progress option writes."""

    # ffmpeg pads some values, for example "speed= 5.3x".
    KEY_RE = re.compile(r"[a-z][a-z0-9_]*= *\S*")

    def __init__(self) -> None:
        self.seconds = 0.0
        self.speed: Optional[float] = None
        self.size = 0  # bytes written so far

    def feed(self, line: str) -> bool:
        """Take one line. True if it was a progress line (not for the log)."""
        if not self.KEY_RE.fullmatch(line):
            return False
        key, _, value = line.partition("=")
        value = value.strip()
        if key in ("out_time_us", "out_time_ms") and value.isdigit():
            # Both are in microseconds, despite the name.
            self.seconds = int(value) / 1_000_000
        elif key == "total_size" and value.isdigit():
            self.size = int(value)
        elif key == "speed":
            try:
                self.speed = float(value.rstrip("x"))
            except ValueError:
                self.speed = None
        return True

    def status(self, label: str, total: Optional[float]) -> Tuple[str, Optional[float]]:
        """A status line and a percentage (None if the length is unknown)."""
        if not total or total <= 0:
            return f"{label}  {_mmss(self.seconds)} done", None
        pct = min(100.0, self.seconds / total * 100)
        if self.speed and self.speed > 0:
            label += f"  ETA {_mmss(max(0.0, total - self.seconds) / self.speed)}"
        return label, pct


def _mmss(seconds: float) -> str:
    whole = int(seconds)
    h, rest = divmod(whole, 3600)
    m, sec = divmod(rest, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


def _size(n: float) -> str:
    """1536 -> "1.5 KB", for the recording status."""
    for unit in ("bytes", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "bytes" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


def recording_status(seconds: Optional[float], size: Optional[float]) -> str:
    """"Recording  12:34  85.2 MB", leaving out what isn't known."""
    parts = ["Recording"]
    if seconds is not None:
        parts.append(_mmss(seconds))
    if size:
        parts.append(_size(size))
    return "  ".join(parts)


def no_av1(fmt: str) -> str:
    """fmt with AV1 video ruled out first, and fmt as it was as the
    fallback. "bv*+ba/b" -> "bv*[vcodec!^=?av01]+ba/b[vcodec!^=?av01]/bv*+ba/b"."""
    alts = []
    for alt in fmt.split("/"):
        parts = []
        for part in alt.split("+"):
            m = re.match(r"(bv\*?|b)(?![a-z])", part)
            parts.append(part[: m.end()] + NO_AV1 + part[m.end():] if m else part)
        alts.append("+".join(parts))
    return "/".join(alts + fmt.split("/"))


def build_ytdlp_command(
    tools: Tools,
    url: str,
    settings: Settings,
    dest_dir: Path,
    paths_file: Path,
    section: Optional[Section] = None,
    whole_playlist: bool = False,
    cut_encoder: Optional["Encoder"] = None,
    subs_dir: Optional[Path] = None,
    live: bool = False,
    to_stdout: bool = False,
) -> List[str]:
    """live: record a live stream (see the "Live streams" part of the
    README). Sections and subtitles don't apply then.
    to_stdout: with live, write the recording to yt-dlp's output for
    ClipClaw to save in blocks (see Job._record). Everything else yt-dlp
    and its ffmpeg say goes to stderr then, and the name the recording
    would have had goes to name_file(paths_file)."""
    if live:
        section, subs_dir = None, None
    to_stdout = to_stdout and live
    template = OUTPUT_TEMPLATE
    # pipe:2 when the recording itself goes to stdout.
    ffmpeg_args = f"-hide_banner -loglevel error -nostats -progress pipe:{2 if to_stdout else 1}"
    if section and cut_encoder:
        # An exact cut re-encodes the clip, and ffmpeg would pick x264 on
        # the CPU. These go after yt-dlp's own output options, so they
        # choose the encoder. 8-bit 4:2:0, because hardware H.264
        # encoders can't take 10-bit (HDR) video.
        ffmpeg_args += " " + " ".join(cut_encoder.args) + " -pix_fmt yuv420p"
    if section:
        template = OUTPUT_TEMPLATE.replace(".%(ext)s", f" [{section.label()}].%(ext)s")
    cmd = _common_ytdlp_args(tools, settings) + [
        # Playlists are normally split into one link per video first (see
        # Job.expand), so each video is its own item that can fail and be
        # retried on its own.
        "--yes-playlist" if whole_playlist else "--no-playlist",
        "--ffmpeg-location",
        str(tools.ffmpeg.parent),
        # When yt-dlp downloads with ffmpeg (sections, some live streams),
        # keep ffmpeg's banner and encoder statistics out of the log.
        # -progress makes ffmpeg write out_time_us= and speed= lines to the
        # same output we read, so clip downloads get a percentage and ETA.
        "--downloader-args",
        f"ffmpeg:{ffmpeg_args}",
        "--progress-template",
        # The last two are for live streams, which have no percentage.
        f"download:{PROGRESS_PREFIX} %(progress._percent_str)s|%(progress._speed_str)s|%(progress._eta_str)s"
        "|%(progress.downloaded_bytes)s|%(progress.elapsed)s",
        "--print-to-file",
        "after_move:filepath",
        str(paths_file),
    ]
    # yt-dlp warns that -P does nothing when writing to stdout.
    cmd += ["-o", "-"] if to_stdout else ["-P", str(dest_dir), "-o", template]
    if to_stdout:
        # S makes each part safe in a file name, on Windows too.
        cmd += ["--print-to-file", "before_dl:%(title)S [%(id)S]", str(name_file(paths_file))]
    lang = settings.audio_lang

    def fmt(formats: str) -> str:
        return subtitles.audio_format(formats, lang)

    if live:
        # Always MPEG-TS: a TS file plays even when the recording stops
        # early or the connection drops. No fixups, remuxing or audio
        # extraction by yt-dlp: they would turn it into an MP4 (or MP3)
        # once it ends. ClipClaw converts it afterwards, if asked.
        cmd += ["--hls-use-mpegts", "--fixup", "never"]
        if settings.live_from_start:
            cmd += ["--live-from-start"]
        if settings.live_wait:
            # MIN-MAX the same, so it checks every 30 seconds even when
            # the site says the stream starts hours from now.
            cmd += ["--wait-for-video", f"{LIVE_WAIT_SECONDS}-{LIVE_WAIT_SECONDS}"]
        if settings.audio_only:
            cmd += ["-f", fmt(FORMAT_AUDIO_M4A if settings.audio_format == AUDIO_M4A else FORMAT_AUDIO)]
        elif settings.convert_1080p50:
            cmd += ["-f", no_av1(fmt(FORMAT_CONVERT)), "-S", SORT_CONVERT, "--merge-output-format", "mkv"]
        elif settings.quality == QUALITY_MP4:
            cmd += ["-f", no_av1(fmt(FORMAT_MP4)), "--merge-output-format", "mp4"]
        else:
            cmd += ["-f", no_av1(fmt(FORMAT_BEST))]
    elif settings.audio_only:
        if settings.audio_format == AUDIO_M4A:
            cmd += ["-f", fmt(FORMAT_AUDIO_M4A), "-x", "--audio-format", "m4a"]
        else:
            cmd += ["-f", fmt(FORMAT_AUDIO), "-x", "--audio-format", "mp3", "--audio-quality", "0"]
        cmd += ["--embed-metadata"]
    elif settings.convert_1080p50:
        cmd += ["-f", fmt(FORMAT_CONVERT), "-S", SORT_CONVERT, "--merge-output-format", "mkv"]
    elif settings.quality == QUALITY_MP4:
        cmd += ["-f", fmt(FORMAT_MP4), "--merge-output-format", "mp4", "--remux-video", "mp4"]
    else:
        cmd += ["-f", fmt(FORMAT_BEST)]
        if section:
            # An exact cut means re-encoding, and ffmpeg's default encoder
            # for WebM is VP9, which is very slow. MKV gets H.264 instead.
            cmd += ["--merge-output-format", "mkv"]
    if section:
        # Without --force-keyframes-at-cuts the clip starts at the nearest
        # keyframe, which can be several seconds early.
        cmd += ["--download-sections", section.ytdlp_arg(), "--force-keyframes-at-cuts"]
        # The video's length, for the progress of a clip that runs to the end.
        cmd += ["--print-to-file", "before_dl:%(duration)s", str(duration_file(paths_file))]
    if lang:
        # The audio's language, to say so when the video doesn't have the
        # one asked for. With "video+audio" the audio is the last format.
        cmd += [
            "--print-to-file",
            "before_dl:%(requested_formats.-1.language,language)s",
            str(language_file(paths_file)),
        ]
    if settings.burning and subs_dir:
        # Into their own folder, so they never land next to the video.
        # yt-dlp prefers proper subtitles over auto-generated ones in the
        # same language. ffmpeg burns SRT in; yt-dlp converts the rest.
        cmd += ["--write-subs"]
        if settings.subs_auto:
            cmd += ["--write-auto-subs"]
        cmd += [
            "--sub-langs",
            subtitles.sub_langs_arg(settings.subs_lang),
            "--sub-format",
            "srt/vtt/ass/best",
            "--convert-subs",
            "srt",
            "-P",
            f"subtitle:{subs_dir}",
        ]
    cmd += ["--", url]
    return cmd


# --------------------------------------------------------------------------
# ffmpeg conversion
# --------------------------------------------------------------------------


@dataclass
class VideoInfo:
    width: int
    height: int
    duration: float
    has_audio: bool

    @property
    def vertical(self) -> bool:
        return self.height > self.width


def probe(ffprobe: Path, path: Path) -> VideoInfo:
    result = subprocess.run(
        [
            str(ffprobe),
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type,width,height:stream_side_data=rotation:stream_tags=rotate:format=duration",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        # ffprobe writes UTF-8. Without this, Windows decodes with the ANSI
        # code page, and an error naming a file with emoji or Chinese
        # characters raises UnicodeDecodeError instead of saying what's wrong.
        encoding="utf-8",
        errors="replace",
        stdin=subprocess.DEVNULL,
        creationflags=_no_window(),
        check=False,
    )
    if result.returncode != 0:
        detail = " / ".join(result.stderr.strip().splitlines()[-3:])
        raise RuntimeError(f"ffprobe couldn't read the download: {detail or f'code {result.returncode}'}")
    try:
        data = json.loads(result.stdout)
        if not isinstance(data, dict):
            raise ValueError("not a JSON object")
    except ValueError as exc:
        raise RuntimeError(f"ffprobe gave an unexpected answer: {exc}") from exc
    streams = [s for s in data.get("streams") or [] if isinstance(s, dict)]
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not video:
        raise RuntimeError("No video stream found")
    try:
        width, height = int(video["width"]), int(video["height"])
    except (KeyError, TypeError, ValueError):
        raise RuntimeError("ffprobe couldn't tell the video's size") from None
    rotation = 0
    try:
        for side in video.get("side_data_list", []) or []:
            if "rotation" in side:
                rotation = int(float(side["rotation"]))
        if not rotation and (video.get("tags") or {}).get("rotate"):
            rotation = int(float(video["tags"]["rotate"]))
    except (TypeError, ValueError):
        rotation = 0  # unreadable rotation: treat the video as upright
    # ffmpeg applies rotation metadata when decoding, so swap the sides here
    # to get the size the filter chain actually sees.
    if abs(rotation) % 180 == 90:
        width, height = height, width
    try:
        duration = float((data.get("format") or {}).get("duration") or 0)
    except (TypeError, ValueError):
        duration = 0.0  # unknown length: progress shows time done instead
    has_audio = any(s.get("codec_type") == "audio" for s in streams)
    return VideoInfo(width, height, duration, has_audio)


def video_filter(info: VideoInfo, vertical_mode: str, subs: Optional[str] = None) -> str:
    """Build the -vf chain that turns any input into 1920x1080 at 50 fps.

    Vertical videos are either turned 90 degrees clockwise so they fill the
    frame ("rotate"), or kept upright with black bars at the sides
    ("pillarbox"). Anything that isn't exactly 16:9 after that gets black
    bars rather than being cropped or stretched.

    subs is a subtitle file name to burn in, relative to ffmpeg's working
    folder (see subtitle_filter). It goes after the rotation and scaling,
    so the text is upright and the same size for every video.
    """
    steps = []
    if info.vertical and vertical_mode == VERTICAL_ROTATE:
        steps.append("transpose=clock")
    steps += [
        f"scale={TARGET_W}:{TARGET_H}:force_original_aspect_ratio=decrease:flags=lanczos",
        f"pad={TARGET_W}:{TARGET_H}:(ow-iw)/2:(oh-ih)/2:color=black",
        "setsar=1",
    ]
    if subs:
        steps.append(subtitle_filter(subs))
    steps += [
        f"fps={TARGET_FPS}",
        "format=yuv420p",
    ]
    return ",".join(steps)


def subtitle_filter(name: str) -> str:
    """Burn in the subtitle file name. A bare name in ffmpeg's working
    folder, because Windows paths ("C:\\...") need several layers of
    escaping inside a filter. Our names are "subs-0.srt" and so on."""
    if not re.fullmatch(r"[\w.-]+", name):
        raise ValueError(f"unsafe subtitle file name: {name!r}")
    return f"subtitles={name}"


@dataclass(frozen=True)
class Encoder:
    name: str  # ffmpeg's encoder name
    label: str  # for the log
    args: Tuple[str, ...]

    @property
    def gpu(self) -> bool:
        return self.name != "libx264"


X264 = Encoder(
    "libx264",
    "x264 on the CPU",
    ("-c:v", "libx264", "-preset", "medium", "-crf", "18", "-profile:v", "high", "-level:v", "4.2"),
)
# Settings aimed at roughly the look of x264 at CRF 18. Hardware encoders
# need a few more bits than x264 for the same quality.
NVENC = Encoder(
    "h264_nvenc",
    "the NVIDIA graphics card (NVENC)",
    ("-c:v", "h264_nvenc", "-preset", "p5", "-tune", "hq", "-rc", "vbr", "-cq", "19", "-b:v", "0",
     "-profile:v", "high"),
)
QSV = Encoder(
    "h264_qsv",
    "Intel Quick Sync",
    ("-c:v", "h264_qsv", "-preset", "medium", "-global_quality", "20", "-profile:v", "high"),
)
AMF = Encoder(
    "h264_amf",
    "the AMD graphics card (AMF)",
    ("-c:v", "h264_amf", "-quality", "quality", "-rc", "cqp", "-qp_i", "18", "-qp_p", "20", "-qp_b", "22",
     "-profile:v", "high"),
)
# Constant-quality mode only works on Apple Silicon, so use a bitrate. 12
# Mbit/s is plenty for 1080p50.
VIDEOTOOLBOX = Encoder(
    "h264_videotoolbox",
    "the Mac's video encoder (VideoToolbox)",
    ("-c:v", "h264_videotoolbox", "-b:v", "12M", "-profile:v", "high"),
)


def gpu_candidates(sysname: str) -> List[Encoder]:
    if sysname == "macos":
        return [VIDEOTOOLBOX]
    if sysname == "windows":
        return [NVENC, QSV, AMF]
    return [NVENC, QSV]


def listed_encoders(ffmpeg_encoders_output: str) -> set:
    """Encoder names from `ffmpeg -encoders`. Lines look like
    " V....D h264_nvenc           NVIDIA NVENC H.264 encoder"."""
    names = set()
    for line in ffmpeg_encoders_output.splitlines():
        parts = line.split()
        if (
            len(parts) >= 2
            and re.fullmatch(r"[VAS][A-Z.]{5}", parts[0])
            and re.fullmatch(r"\w[\w-]*", parts[1])
        ):
            names.add(parts[1])
    return names


def _encoders_output(ffmpeg: Path) -> str:
    try:
        return subprocess.run(
            [str(ffmpeg), "-hide_banner", "-encoders"], capture_output=True, encoding="utf-8", errors="replace",
            stdin=subprocess.DEVNULL, timeout=30, creationflags=_no_window(), check=False,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def _test_encoder(ffmpeg: Path, enc: Encoder) -> bool:
    """Encode one second of black 1080p50 to nowhere. Being listed only
    means ffmpeg was built with the encoder, not that this PC has the
    hardware and driver for it."""
    cmd = [
        str(ffmpeg), "-hide_banner", "-loglevel", "error", "-nostdin",
        "-f", "lavfi", "-i", f"color=c=black:s={TARGET_W}x{TARGET_H}:r={TARGET_FPS}",
        "-t", "1", "-vf", "format=yuv420p", *enc.args, "-g", "100", "-an", "-f", "null", "-",
    ]
    try:
        r = subprocess.run(
            cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
            timeout=30, creationflags=_no_window(), check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0


_encoder_cache: Dict[str, Encoder] = {}
_encoder_lock = threading.Lock()


def pick_encoder(ffmpeg: Path, use_gpu: bool, log: Optional[Log] = None) -> Encoder:
    """The first hardware encoder that works on this computer, else x264.

    Checked once per ffmpeg binary per session, which takes a second or
    two.
    """
    if not use_gpu:
        return X264
    key = str(ffmpeg)
    with _encoder_lock:
        if key in _encoder_cache:
            return _encoder_cache[key]
        chosen = X264
        listed = listed_encoders(_encoders_output(ffmpeg))
        for enc in gpu_candidates(paths.system()):
            if enc.name in listed and _test_encoder(ffmpeg, enc):
                chosen = enc
                break
        if log:
            if chosen.gpu:
                log(f"Converting with {chosen.label}.")
            else:
                log("No graphics card encoder works here, so converting with x264 on the CPU.")
        _encoder_cache[key] = chosen
        return chosen


def forget_encoder(ffmpeg: Path) -> None:
    """Use x264 for the rest of the session after a hardware encode failed."""
    with _encoder_lock:
        _encoder_cache[str(ffmpeg)] = X264


def build_ffmpeg_command(
    ffmpeg: Path,
    src: Path,
    dst: Path,
    info: VideoInfo,
    vertical_mode: str,
    encoder: Encoder = X264,
    subs: Optional[str] = None,
) -> List[str]:
    cmd = [
        str(ffmpeg),
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostdin",
        "-y",
        "-i",
        str(src),
        "-map",
        "0:v:0",
    ]
    if info.has_audio:
        cmd += ["-map", "0:a:0"]
    cmd += [
        "-vf",
        video_filter(info, vertical_mode, subs),
        *encoder.args,
        "-g",
        "100",
    ]
    if info.has_audio:
        cmd += ["-c:a", "aac", "-b:a", "192k", "-ar", "48000"]
    cmd += [
        "-map_metadata",
        "0",
        "-movflags",
        "+faststart",
        "-progress",
        "pipe:1",
        "-nostats",
        str(dst),
    ]
    return cmd


def build_burn_command(
    ffmpeg: Path, src: Path, dst: Path, subs: str, encoder: Encoder = X264
) -> List[str]:
    """Burn subtitles into src without converting it. The video is
    re-encoded at its own size and frame rate; the audio is copied."""
    cmd = [
        str(ffmpeg), "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
        "-i", str(src),
        "-map", "0:v:0", "-map", "0:a?",
        # 8-bit 4:2:0: hardware encoders and the "high" profile can't take
        # 10-bit (HDR) video.
        "-vf", f"{subtitle_filter(subs)},format=yuv420p",
        *encoder.args,
        "-c:a", "copy",
        "-map_metadata", "0",
    ]
    if dst.suffix.lower() == ".mp4":
        cmd += ["-movflags", "+faststart"]
    cmd += ["-progress", "pipe:1", "-nostats", str(dst)]
    return cmd


@dataclass
class Container:
    """What ffprobe says about a file, for live recordings."""

    format_name: str  # "mpegts", "mov,mp4,m4a,3gp,3g2,mj2", "matroska,webm"...
    duration: float  # 0 if unknown
    has_video: bool
    has_audio: bool

    @property
    def mpegts(self) -> bool:
        return "mpegts" in self.format_name.split(",")


def probe_container(ffprobe: Path, path: Path) -> Optional[Container]:
    """None if ffprobe can't read the file at all."""
    try:
        result = subprocess.run(
            [str(ffprobe), "-v", "error", "-show_entries", "stream=codec_type:format=format_name,duration",
             "-of", "json", str(path)],
            capture_output=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL,
            timeout=120, creationflags=_no_window(), check=False,
        )
        data = json.loads(result.stdout or "{}")
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    if result.returncode != 0 or not isinstance(data, dict):
        return None
    fmt = data.get("format") if isinstance(data.get("format"), dict) else {}
    kinds = {s.get("codec_type") for s in data.get("streams") or [] if isinstance(s, dict)}
    try:
        duration = float(fmt.get("duration") or 0)
    except (TypeError, ValueError):
        duration = 0.0
    return Container(str(fmt.get("format_name") or ""), duration, "video" in kinds, "audio" in kinds)


def build_remux_command(ffmpeg: Path, src: Path, dst: Path) -> List[str]:
    """Copy src's video and audio into an MP4 without re-encoding. The MP4
    muxer fixes up TS's AAC audio by itself."""
    return [
        str(ffmpeg), "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
        "-i", str(src), "-map", "0:v?", "-map", "0:a?", "-c", "copy",
        "-map_metadata", "0", "-movflags", "+faststart",
        "-progress", "pipe:1", "-nostats", str(dst),
    ]


def build_audio_command(ffmpeg: Path, src: Path, dst: Path, copy: bool = False) -> List[str]:
    """The first audio track of src as an MP3 (highest VBR quality) or
    M4A. copy keeps the audio as it is, for AAC into M4A."""
    if dst.suffix.lower() == ".mp3":
        codec = ["-c:a", "libmp3lame", "-q:a", "0"]
    elif copy:
        codec = ["-c:a", "copy"]
    else:
        codec = ["-c:a", "aac", "-b:a", "192k"]
    return [
        str(ffmpeg), "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
        "-i", str(src), "-map", "0:a:0", "-vn", *codec, "-map_metadata", "0",
        "-progress", "pipe:1", "-nostats", str(dst),
    ]


def build_join_command(ffmpeg: Path, parts: List[Path], dst: Path) -> List[str]:
    """Join the separate video and audio files of a recording from the
    start that was stopped before yt-dlp could join them."""
    cmd = [str(ffmpeg), "-hide_banner", "-loglevel", "error", "-nostdin", "-y"]
    for p in parts:
        cmd += ["-i", str(p)]
    for i in range(len(parts)):
        cmd += ["-map", str(i)]
    return cmd + ["-c", "copy", "-progress", "pipe:1", "-nostats", str(dst)]


def block_files(base: Path, ext: str) -> List[Path]:
    """The blocks of a recording saved in blocks, in order:
    "Title [id] 001.ts", "Title [id] 002.ts"..."""
    found = []
    for p in base.parent.glob(glob.escape(base.name) + " [0-9][0-9][0-9]*" + glob.escape(ext)):
        number = p.name[len(base.name) + 1: -len(ext)]
        if number.isdigit() and p.is_file():
            found.append((int(number), p))
    return [p for _, p in sorted(found)]


def free_block_base(out_dir: Path, name: str) -> Path:
    """out_dir/name, or "name (2)", "name (3)"... if blocks with that
    name are already there, so a second recording never overwrites them."""
    base, n = out_dir / name, 2
    while any(out_dir.glob(glob.escape(base.name) + " [0-9][0-9][0-9]*")):
        base, n = out_dir / f"{name} ({n})", n + 1
    return base


def build_segment_command(ffmpeg: Path, src: str, base: Path, ext: str, seconds: int) -> List[str]:
    """Copy src into blocks of about `seconds` each, named after base:
    "base 001.ts", "base 002.ts"... src is a file, or "pipe:0" to read
    the recording as yt-dlp writes it.

    ffmpeg's segment muxer starts each block on the first keyframe after
    the time is up, so a block can run a few seconds over or under. Every
    frame and every bit of audio goes into exactly one block, with the
    stream's own timestamps, so the blocks join back with nothing missing
    or repeated."""
    # The segment muxer reads % in the name as a number to fill in.
    pattern = str(base).replace("%", "%%") + " %03d" + ext
    return [
        str(ffmpeg), "-hide_banner", "-loglevel", "error", "-nostdin",
        "-i", src, "-map", "0:v?", "-map", "0:a?", "-c", "copy",
        "-f", "segment", "-segment_time", str(seconds), "-segment_start_number", "1",
        "-progress", "pipe:1", "-nostats", pattern,
    ]


def _subs_tag(subs_lang: Optional[str]) -> str:
    return f" [{subs_lang} subs]" if subs_lang else ""


def converted_name(src: Path, subs_lang: Optional[str] = None) -> str:
    return f"{src.stem} [1080p50]{_subs_tag(subs_lang)}.mp4"


def burned_name(src: Path, subs_lang: str) -> str:
    """H.264 goes in MP4 or MKV. A WebM (VP9) download becomes MKV."""
    ext = ".mp4" if src.suffix.lower() == ".mp4" else ".mkv"
    return f"{src.stem}{_subs_tag(subs_lang)}{ext}"


def unique_path(path: Path) -> Path:
    """path, or "name (2).ext", "name (3).ext"... if it already exists."""
    if not path.exists():
        return path
    n = 2
    while True:
        candidate = path.with_name(f"{path.stem} ({n}){path.suffix}")
        if not candidate.exists():
            return candidate
        n += 1


def _kill_tree(proc: subprocess.Popen) -> None:
    """Stop proc and everything it started.

    yt-dlp starts ffmpeg itself to merge streams, and on Windows the
    standalone yt-dlp.exe runs as two processes. Stopping only the direct
    child would leave those running.
    """
    if proc.poll() is not None:
        return
    if os.name == "nt":
        try:
            subprocess.run(
                [paths.windows_tool("taskkill.exe"), "/T", "/F", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=_no_window(),
                timeout=15,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            pass
        if proc.poll() is None:
            proc.kill()
        return
    # On macOS and Linux the child leads its own process group (see _popen).
    try:
        os.killpg(proc.pid, signal.SIGTERM)
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        proc.kill()


class _BlockSaver:
    """Saves a live recording in blocks while it's recorded.

    yt-dlp writes the recording to its output (see to_stdout in
    build_ytdlp_command). A thread of its own passes it on to ffmpeg's
    segment muxer, which cuts a new file every so often. ffmpeg only
    starts once the first bytes arrive, when yt-dlp has said what the
    stream is called. When yt-dlp ends, however it ends, ffmpeg reads
    to the end and closes the last block properly.
    """

    def __init__(self, job: "Job", source, ytdlp: subprocess.Popen, out_dir: Path, name_path: Path,
                 tmpdir: Path, seconds: int):
        self.job = job
        self.source = source
        self.ytdlp = ytdlp
        self.out_dir = out_dir
        self.name_path = name_path
        self.tmpdir = tmpdir
        self.seconds = seconds
        self.base: Optional[Path] = None
        self.ext = ".ts"
        self.error = ""
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def join(self) -> None:
        self._thread.join()

    @property
    def files(self) -> List[Path]:
        if self.base is None:
            return []
        return [p for p in block_files(self.base, self.ext) if p.stat().st_size > 0]

    def _name(self) -> str:
        try:
            name = self.name_path.read_text(encoding="utf-8").strip().splitlines()[-1].strip()
        except (OSError, IndexError):
            name = ""
        if not name:
            return "Live recording"
        # The same 150-byte limit on the title as OUTPUT_TEMPLATE.
        title, sep, rest = name.rpartition(" [")
        if sep and len(title.encode("utf-8")) > 150:
            title = title.encode("utf-8")[:150].decode("utf-8", errors="ignore").rstrip()
            name = title + sep + rest
        return name

    def _start(self, first: bytes) -> subprocess.Popen:
        # MPEG-TS starts with its sync byte. Anything else (a stream that
        # isn't live after all, say) goes into MKV, which takes any codec.
        self.ext = ".ts" if first[:1] == b"G" else ".mkv"
        self.base = free_block_base(self.out_dir, self._name())
        minutes = self.seconds // 60
        self.job.log(
            f"Saving it in {minutes}-minute blocks: {self.base.name} 001{self.ext}, "
            f"{self.base.name} 002{self.ext} and so on."
        )
        cmd = build_segment_command(self.job.tools.ffmpeg, "pipe:0", self.base, self.ext, self.seconds)
        self._errors = open(self.tmpdir / "blocks.log", "w+b")
        extra = {} if os.name == "nt" else {"start_new_session": True}
        return subprocess.Popen(
            cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=self._errors,
            creationflags=_no_window(), **extra,
        )

    def _run(self) -> None:
        seg: Optional[subprocess.Popen] = None
        try:
            while True:
                chunk = self.source.read1(1 << 16)
                if not chunk:
                    break
                if seg is None:
                    try:
                        seg = self._start(chunk)
                    except OSError as exc:
                        self.error = str(exc)
                        break
                try:
                    assert seg.stdin is not None
                    seg.stdin.write(chunk)
                except OSError:
                    self.error = "ffmpeg stopped"
                    break
        except OSError as exc:
            self.error = str(exc)
        finally:
            if self.error:
                # ffmpeg can't take any more: stop yt-dlp too, and read
                # what it has left so it isn't stuck writing.
                _kill_tree(self.ytdlp)
                try:
                    while self.source.read1(1 << 16):
                        pass
                except (OSError, ValueError):
                    pass
            if seg is not None:
                self._close(seg)

    def _close(self, seg: subprocess.Popen) -> None:
        try:
            assert seg.stdin is not None
            seg.stdin.close()
        except OSError:
            pass
        try:
            seg.wait(timeout=60)
        except subprocess.TimeoutExpired:
            _kill_tree(seg)
            seg.wait()
        try:
            self._errors.seek(0)
            said = self._errors.read().decode("utf-8", errors="replace").strip()
            self._errors.close()
        except (OSError, ValueError):
            said = ""
        if seg.returncode != 0:
            lines = [line for line in said.splitlines() if line.strip()]
            self.error = " / ".join(lines[-3:]) or self.error or f"ffmpeg exited with code {seg.returncode}"


# --------------------------------------------------------------------------
# Job runner
# --------------------------------------------------------------------------


class Job:
    """Downloads one URL. Call run() from a worker thread."""

    def __init__(
        self,
        tools: Tools,
        settings: Settings,
        log: Log,
        progress: Progress,
        section: Optional[Section] = None,
        live: bool = False,
        recording: Optional[Callable[[bool], None]] = None,
    ):
        """live: record live streams (see _run_live). recording is called
        with True when a recording (or the wait for one) starts and False
        when it ends, so the window can offer Stop recording."""
        self.tools = tools
        self.settings = settings
        self.section = None if live else section
        self.live = live
        self.log = log
        self.progress = progress
        self._on_recording = recording or (lambda on: None)
        self._proc: Optional[subprocess.Popen] = None
        self._lock = threading.Lock()
        self._cancel = threading.Event()
        self._stop = threading.Event()
        self._recording = False

    @property
    def cancelled(self) -> bool:
        return self._cancel.is_set()

    @property
    def stopped(self) -> bool:
        """True after Stop recording."""
        return self._stop.is_set()

    @property
    def recording(self) -> bool:
        with self._lock:
            return self._recording

    def stop_recording(self) -> None:
        """End the live recording that's running and keep what it has so far.

        The processes are stopped as Cancel stops them. ffmpeg writes
        MPEG-TS, which plays even when it's cut off, and _record picks the
        file up from where yt-dlp was writing it. Unlike cancel(), the
        recording is still converted afterwards when that's ticked.
        Safe to call from any thread.
        """
        with self._lock:
            if not self._recording:
                return
            self._stop.set()
            proc = self._proc
        if proc:
            _kill_tree(proc)

    def cancel(self) -> None:
        """Stop the running download or conversion, and any that would start.

        Safe to call from any thread, at any time: a process that starts
        after this is stopped straight away by _popen.
        """
        self._cancel.set()
        with self._lock:
            proc = self._proc
        if proc:
            _kill_tree(proc)

    def _popen(self, cmd: List[str], cwd: Optional[Path] = None, binary: bool = False) -> subprocess.Popen:
        """binary: stdout gives bytes, and stderr is a pipe of its own."""
        env = os.environ.copy()
        # Make the managed binaries findable even if a flag misses one.
        env["PATH"] = str(self.tools.ffmpeg.parent) + os.pathsep + env.get("PATH", "")
        env["PYTHONIOENCODING"] = "utf-8"
        extra = {} if os.name == "nt" else {"start_new_session": True}
        with self._lock:
            if self._cancel.is_set():
                raise Cancelled()
            text = {} if binary else {"text": True, "encoding": "utf-8", "errors": "replace", "bufsize": 1}
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE if binary else subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                env=env,
                cwd=str(cwd) if cwd else None,
                creationflags=_no_window(),
                **text,
                **extra,
            )
            self._proc = proc
        return proc

    def _finish(self, proc: subprocess.Popen) -> None:
        """Wait for proc. If cancelled, stop it first: a process whose output
        is no longer read would otherwise block forever on a full pipe."""
        if self._cancel.is_set():
            _kill_tree(proc)
        proc.wait()
        with self._lock:
            self._proc = None

    def expand(self, url: str) -> List[Tuple[str, bool]]:
        """Split a playlist or channel link into one link per video.

        Returns (link, whole_playlist) pairs. A link that isn't a playlist
        comes back as it is. If yt-dlp can't give a plain link for every
        video, the playlist comes back as one item that yt-dlp downloads
        in one go.
        """
        cmd = build_ytdlp_list_command(self.tools, url, self.settings)
        self.log(f"Reading {url}")
        proc = self._popen(cmd)
        entries: List[str] = []
        last_error = ""
        assert proc.stdout is not None
        for line in proc.stdout:
            if self._cancel.is_set():
                break
            line = line.rstrip()
            if line.startswith(ENTRY_PREFIX):
                entries.append(line[len(ENTRY_PREFIX):].strip())
                continue
            if line.startswith("ERROR:"):
                last_error = line
            if line:
                self.log(line)
        self._finish(proc)
        if self._cancel.is_set():
            raise Cancelled()
        if not entries:
            raise RuntimeError(last_error or f"yt-dlp exited with code {proc.returncode}")
        if len(entries) == 1:
            return [(url, False)]
        if not all(e.startswith(("https://", "http://")) for e in entries):
            self.log("Couldn't list this playlist video by video, so downloading it in one go.")
            return [(url, True)]
        self.log(f"Found {len(entries)} videos.")
        return [(e, False) for e in entries]

    def run(self, url: str, whole_playlist: bool = False) -> List[Path]:
        if self._cancel.is_set() or self._stop.is_set():
            raise Cancelled()
        out_dir = Path(self.settings.output_dir).expanduser()
        out_dir.mkdir(parents=True, exist_ok=True)
        if self.live:
            return self._run_live(url, out_dir)
        # ignore_cleanup_errors: on Windows a file can stay locked for a
        # moment after its process is killed. A leftover temp folder is
        # better than turning a Cancel into a failure.
        with tempfile.TemporaryDirectory(
            prefix=".clipclaw-", dir=out_dir, ignore_cleanup_errors=True
        ) as tmp:
            tmpdir = Path(tmp)
            paths_file = tmpdir / "files.txt"
            # When converting or burning in subtitles, download into the
            # temp folder so only the finished file lands in the output
            # folder.
            converting = self.settings.converting
            burning = self.settings.burning
            subs_dir = tmpdir / "subs" if burning else None
            dl_dir = tmpdir if converting or burning else out_dir
            files = self._download(url, dl_dir, paths_file, whole_playlist, subs_dir)
            self._check_audio_language(paths_file)
            if not (converting or burning):
                return files
            results = []
            for i, src in enumerate(files):
                subs = self._prepare_subs(src, subs_dir, tmpdir, i) if subs_dir else None
                subs_lang = self.settings.subs_lang if subs else None
                # Work inside the temp folder, then move the finished file
                # into place, so a crash never leaves a half-written file
                # that looks complete, and an earlier copy is never
                # overwritten.
                if converting:
                    part = tmpdir / f"converting-{i}.mp4"
                    self._convert(src, part, subs)
                    dst = unique_path(out_dir / converted_name(src, subs_lang))
                elif subs and subs_lang:
                    name = burned_name(src, subs_lang)
                    part = tmpdir / f"burning-{i}{Path(name).suffix}"
                    self._burn(src, part, subs)
                    dst = unique_path(out_dir / name)
                else:
                    # No subtitles in that language: keep the download.
                    part = src
                    dst = unique_path(out_dir / src.name)
                os.replace(part, dst)
                results.append(dst)
            return results

    # ------------------------------------------------------------ live

    def _run_live(self, url: str, out_dir: Path) -> List[Path]:
        """Record a live stream into out_dir as MPEG-TS, then convert it
        if "Convert with ffmpeg when it ends" is ticked.

        The recording goes straight into the Save to folder, not the temp
        folder, so it's never lost: not when you stop it, not when the
        connection drops and not when ClipClaw closes. The temp folder
        only holds conversions until they're done.
        """
        with tempfile.TemporaryDirectory(
            prefix=".clipclaw-", dir=out_dir, ignore_cleanup_errors=True
        ) as tmp:
            tmpdir = Path(tmp)
            recorded = self._record(url, out_dir, tmpdir / "files.txt")
            self._check_audio_language(tmpdir / "files.txt")
            if self._block_seconds() and self.settings.live_from_start:
                # Recorded whole (see _record): cut it up now.
                recorded = [b for f in recorded for b in self._split_recording(f)]
            if not self.settings.live_convert:
                return recorded
            results = []
            for i, src in enumerate(recorded):
                try:
                    results.append(self._convert_recording(src, tmpdir, i))
                except Cancelled:
                    for f in recorded[i:]:
                        self.log(f"Kept the recording: {f}")
                    raise
                except Exception as exc:
                    # Never fail the link: Retry failed would record the
                    # stream again instead of converting what's here.
                    self.log(f"Couldn't convert the recording ({exc}). It's kept as {src.name}.")
                    results.append(src)
            return results

    def _block_seconds(self) -> int:
        """How long each block is, or 0 to keep the recording whole."""
        s = self.settings
        return s.live_split_minutes * 60 if s.live_split else 0

    def _split_recording(self, src: Path) -> List[Path]:
        """Cut a finished recording into blocks, then delete it. If ffmpeg
        can't, the recording is kept whole."""
        seconds = self._block_seconds()
        base = free_block_base(src.parent, src.stem)
        self.log(f"Cutting the recording into {seconds // 60}-minute blocks.")
        info = probe_container(self.tools.ffprobe, src)
        cmd = build_segment_command(self.tools.ffmpeg, str(src), base, src.suffix, seconds)
        try:
            error = self._run_ffmpeg(cmd, base.with_name(base.name + " 001" + src.suffix), "Cutting into blocks",
                                     info.duration if info else 0.0)
        except Cancelled:
            for b in block_files(base, src.suffix):
                b.unlink(missing_ok=True)
            self.log(f"Kept the recording: {src}")
            raise
        blocks = block_files(base, src.suffix)
        if error or not blocks:
            for b in blocks:
                b.unlink(missing_ok=True)
            self.log(f"Couldn't cut the recording into blocks ({error or 'no blocks'}). It's kept as {src.name}.")
            return [src]
        src.unlink(missing_ok=True)
        self.log(f"Saved {len(blocks)} block{'s' if len(blocks) != 1 else ''}.")
        return blocks

    def _set_recording(self, on: bool) -> None:
        with self._lock:
            self._recording = on
        self._on_recording(on)

    def _record(self, url: str, out_dir: Path, paths_file: Path) -> List[Path]:
        """Record url into out_dir. With blocks ticked, the recording is
        saved in blocks as it comes in (_BlockSaver). Not when recording
        from the start: YouTube sends the video and audio of those
        separately, and yt-dlp can only join them into a file, so the
        recording is cut into blocks once it ends (_split_recording)."""
        seconds = 0 if self.settings.live_from_start else self._block_seconds()
        cmd = build_ytdlp_command(
            self.tools, url, self.settings, out_dir, paths_file, live=True, to_stdout=bool(seconds)
        )
        self.log(f"Recording {url}")
        if self.settings.live_wait:
            self.log(f"If the stream hasn't started, ClipClaw checks again every {LIVE_WAIT_SECONDS} seconds.")
        self._set_recording(True)
        destinations: List[Path] = []
        last_error = ""
        saver: Optional[_BlockSaver] = None
        try:
            proc = self._popen(cmd, binary=bool(seconds))
            if seconds:
                saver = _BlockSaver(self, proc.stdout, proc, out_dir, name_file(paths_file),
                                    paths_file.parent, seconds)
                saver.start()
                # yt-dlp's messages, as text. Like text=True, a \r ends
                # a line too.
                lines = io.TextIOWrapper(proc.stderr, encoding="utf-8", errors="replace")
            else:
                lines = proc.stdout
            state = FfmpegProgress()
            # While waiting for a stream, yt-dlp looks the link up again
            # every 30 seconds. Hold those lines back, and drop them when
            # the stream still hasn't started, so hours of waiting don't
            # fill the log with the same few lines.
            held: List[str] = []
            waiting = False
            assert lines is not None
            for line in lines:
                if self._cancel.is_set():
                    break
                line = line.rstrip()
                m = WAIT_COUNTDOWN_RE.match(line)
                if m:
                    self.progress(f"Waiting for the stream to start. Next check in {m['t']}", None)
                    continue
                if line.startswith("[wait] "):
                    if line.startswith("[wait] Waiting for") and not waiting:
                        waiting = True
                        self.log("The stream hasn't started yet. Waiting for it.")
                    held = []
                    continue
                if state.feed(line):
                    if line.startswith("progress="):
                        self.progress(recording_status(state.seconds, state.size), None)
                    continue
                if line.startswith(PROGRESS_PREFIX):
                    fields = line[len(PROGRESS_PREFIX):].strip().split("|")
                    fields += [""] * (5 - len(fields))
                    try:
                        pct = float(fields[0].strip().rstrip("%"))
                    except ValueError:
                        pct = None
                    if pct is not None:  # not live after all: a normal download
                        self.progress(f"Downloading  {fields[1].strip()}  ETA {fields[2].strip()}", pct)
                        continue

                    def number(text: str) -> Optional[float]:
                        try:
                            return float(text)
                        except ValueError:
                            return None

                    self.progress(recording_status(number(fields[4]), number(fields[3])), None)
                    continue
                d = DESTINATION_RE.match(line)
                if d and not saver:
                    destinations.append(Path(d["p"].strip()))
                if line.startswith("ERROR:"):
                    last_error = line
                if "Writing '%(" in line or not line:
                    continue
                if waiting and not (d or line.startswith("ERROR:")):
                    held.append(line)
                    continue
                for h in held:
                    self.log(h)
                held = []
                waiting = False
                if not (d and saver):  # "Destination: -": _BlockSaver names the blocks
                    self.log(line)
            self._finish(proc)
            if saver:
                saver.join()
        finally:
            self._set_recording(False)

        stopped, cancelled = self._stop.is_set(), self._cancel.is_set()
        finished = proc.returncode == 0 and not (stopped or cancelled)
        if saver:
            files = saver.files
            if saver.error:
                self.log(f"Couldn't save the recording in blocks ({saver.error}).")
                last_error = last_error or saver.error
            if files:
                self.log(f"Saved {len(files)} block{'s' if len(files) != 1 else ''}.")
        else:
            reported: List[Path] = []
            if finished:
                try:
                    reported = [Path(p) for p in paths_file.read_text(encoding="utf-8").splitlines() if p.strip()]
                except OSError:
                    pass
            files = self._collect_recording(destinations, reported, join=not cancelled)
        if cancelled:
            for f in files:
                self.log(f"Kept the recording: {f}")
            raise Cancelled()
        if stopped:
            self.log("Stopped recording." if files else "Stopped before anything was recorded.")
        elif not files:
            raise RuntimeError(last_error or f"yt-dlp exited with code {proc.returncode}")
        elif not finished:
            self.log(f"The recording ended early ({last_error or f'code {proc.returncode}'}). Kept what was recorded.")
        return files

    def _collect_recording(self, destinations: List[Path], reported: List[Path], join: bool = True) -> List[Path]:
        """The files of a recording, however it ended, named for what they
        hold: a recording that's MPEG-TS ends in .ts.

        reported: the files yt-dlp says it finished. Without them (Stop
        recording, a dropped connection), the files are found from the
        "Destination:" lines, as yt-dlp's unfinished .part files.
        join: join the separate video and audio of a recording from the
        start, which yt-dlp only does once the stream ends.
        """
        files = [p for p in reported if p.is_file()]
        if not files:
            for dest in dict.fromkeys(destinations):  # once each, in order
                part = dest.with_name(dest.name + ".part")
                for candidate in (dest, part):
                    if candidate.is_file() and candidate.stat().st_size > 0:
                        files.append(candidate)
                        break
                # yt-dlp's notes for resuming a download, useless now.
                for leftover in dest.parent.glob(glob.escape(dest.name) + ".part-Frag*"):
                    leftover.unlink(missing_ok=True)
                dest.with_name(dest.name + ".ytdl").unlink(missing_ok=True)
        files = [self._name_by_content(f) for f in files]
        if join and len(files) > 1 and all(FORMAT_TAG_RE.search(f.stem) for f in files):
            files = self._join_parts(files)
        return files

    def _name_by_content(self, path: Path) -> Path:
        """Rename "Title [id].mp4.part" or an MPEG-TS "Title [id].mp4" to
        "Title [id].ts", and so on. Returns the new path."""
        name = path.name[: -len(".part")] if path.name.endswith(".part") else path.name
        stem, ext = os.path.splitext(name)
        info = probe_container(self.tools.ffprobe, path)
        if info and info.mpegts:
            ext = ".ts"
        target = path.with_name(stem + ext)
        if target == path:
            return path
        target = unique_path(target)
        os.replace(path, target)
        return target

    def _join_parts(self, parts: List[Path]) -> List[Path]:
        """One MKV from the video and audio files of a stopped recording
        from the start. If ffmpeg can't, they're kept as they are."""
        stem = FORMAT_TAG_RE.sub("", parts[0].stem)
        dst = unique_path(parts[0].with_name(stem + ".mkv"))
        self.log(f"Joining the video and audio into {dst.name}")
        try:
            error = self._run_ffmpeg(build_join_command(self.tools.ffmpeg, parts, dst), dst, "Joining", 0.0)
        except Cancelled:
            return parts
        if error:
            self.log(f"Couldn't join the video and audio ({error}), so they're kept as separate files.")
            return parts
        for p in parts:
            p.unlink(missing_ok=True)
        return [dst]

    def _convert_recording(self, src: Path, tmpdir: Path, index: int) -> Path:
        """Convert one finished recording the way the main options say:
        audio only, 1080p50, or otherwise its streams copied into an MP4.
        The recording is deleted once the new file is in place."""
        s = self.settings
        out_dir = src.parent
        info = probe_container(self.tools.ffprobe, src)
        duration = info.duration if info else 0.0
        if s.audio_only:
            ext = ".m4a" if s.audio_format == AUDIO_M4A else ".mp3"
            part = tmpdir / f"converting-{index}{ext}"
            self.log(f"Saving the recording's audio as {ext[1:].upper()}.")
            error = self._run_ffmpeg(
                build_audio_command(self.tools.ffmpeg, src, part, copy=ext == ".m4a"), part,
                "Converting", duration,
            )
            if error and ext == ".m4a":
                # Not AAC: re-encode it.
                error = self._run_ffmpeg(
                    build_audio_command(self.tools.ffmpeg, src, part), part, "Converting", duration
                )
            if error:
                raise RuntimeError("ffmpeg failed: " + error)
            dst = unique_path(out_dir / (src.stem + ext))
        elif s.convert_1080p50:
            part = tmpdir / f"converting-{index}.mp4"
            self._convert(src, part)
            dst = unique_path(out_dir / converted_name(src))
        else:
            if src.suffix.lower() == ".mp4":
                return src  # already an MP4
            part = tmpdir / f"converting-{index}.mp4"
            self.log("Copying the recording into an MP4, without re-encoding.")
            error = self._run_ffmpeg(
                build_remux_command(self.tools.ffmpeg, src, part), part, "Converting to MP4", duration
            )
            if error:
                raise RuntimeError("ffmpeg failed: " + error)
            dst = unique_path(out_dir / (src.stem + ".mp4"))
        self.progress("Done", 100.0)
        os.replace(part, dst)
        src.unlink(missing_ok=True)
        return dst

    def _check_audio_language(self, paths_file: Path) -> None:
        """Say so when a video has no audio in the language asked for."""
        lang = self.settings.audio_lang
        if not lang:
            return
        try:
            got = language_file(paths_file).read_text(encoding="utf-8").split()
        except OSError:
            return
        name = subtitles.language_name(lang)
        for found in got:
            if found.lower().split("-")[0] == lang.lower().split("-")[0]:
                continue
            if found == "NA":
                self.log(f"The site doesn't say which language this audio is, so it may not be {name}.")
            else:
                self.log(
                    f"No {name} audio for this video, so you get the "
                    f"{subtitles.language_name(found)} audio instead."
                )

    def _prepare_subs(self, src: Path, subs_dir: Path, tmpdir: Path, index: int) -> Optional[str]:
        """Find src's subtitles, tidy them and save them in tmpdir for
        ffmpeg. Returns the file's name there, or None if there are none."""
        lang = self.settings.subs_lang
        name = subtitles.language_name(lang)
        prefix = src.stem + "."
        found = []
        if subs_dir.is_dir():
            found = sorted(
                p for p in subs_dir.iterdir()
                if p.name.startswith(prefix) and p.suffix.lower() in (".srt", ".vtt", ".ass", ".ssa")
            )
        pick = subtitles.pick_file([p.name for p in found], lang)
        if pick is None:
            self.log(f"No {name} subtitles for this video, so it's saved without them.")
            return None
        chosen = found[pick]
        offset = self.section.start if self.section else 0.0
        if chosen.suffix.lower() != ".srt":
            # yt-dlp couldn't turn them into SRT. ffmpeg reads these as
            # they are, but they can't be moved to fit a clip.
            if offset:
                self.log(f"Couldn't line up the {name} subtitles with the clip, so it's saved without them.")
                return None
            out = f"subs-{index}{chosen.suffix.lower()}"
            os.replace(chosen, tmpdir / out)
            return out
        try:
            text = chosen.read_text(encoding="utf-8-sig", errors="replace")
        except OSError as exc:
            self.log(f"Couldn't read the {name} subtitles ({exc}), so the video is saved without them.")
            return None
        tidy, count = subtitles.prepare(text, offset)
        if not count:
            self.log(f"The {name} subtitles are empty for this part, so it's saved without them.")
            return None
        out = f"subs-{index}.srt"
        (tmpdir / out).write_text(tidy, encoding="utf-8")
        return out

    def _download(
        self,
        url: str,
        dest: Path,
        paths_file: Path,
        whole_playlist: bool = False,
        subs_dir: Optional[Path] = None,
    ) -> List[Path]:
        encoder = None
        if self.section and not self.settings.audio_only:
            encoder = pick_encoder(self.tools.ffmpeg, self.settings.gpu_encode, self.log)
            if self._cancel.is_set():
                raise Cancelled()
        if encoder and encoder.gpu:
            try:
                return self._download_once(url, dest, paths_file, whole_playlist, encoder, subs_dir)
            except CutFailed as exc:
                # Same as for conversions: x264 always works, just slower.
                self.log(f"Cutting with {encoder.label} failed ({exc}). Trying again with x264 on the CPU.")
                forget_encoder(self.tools.ffmpeg)
        return self._download_once(url, dest, paths_file, whole_playlist, None, subs_dir)

    def _download_once(
        self,
        url: str,
        dest: Path,
        paths_file: Path,
        whole_playlist: bool,
        encoder: Optional[Encoder],
        subs_dir: Optional[Path] = None,
    ) -> List[Path]:
        cmd = build_ytdlp_command(
            self.tools, url, self.settings, dest, paths_file, self.section, whole_playlist, encoder,
            subs_dir=subs_dir,
        )
        self.log(f"Downloading {url}")
        proc = self._popen(cmd)
        last_error = ""
        cut = FfmpegProgress()
        cut_started = False
        assert proc.stdout is not None
        for line in proc.stdout:
            if self._cancel.is_set():
                break
            line = line.rstrip()
            if cut.feed(line):
                if not line.startswith("progress="):
                    continue  # ffmpeg ends each block of progress lines with progress=
                if not cut_started and self.section:
                    cut_started = True
                    if encoder:
                        self.log(f"Cutting the clip with {encoder.label}. It's re-encoded so the cut is exact.")
                    else:
                        self.log(
                            "Cutting the clip on the CPU. It's re-encoded so the cut is exact, which can "
                            "take a while for long or high-resolution clips."
                        )
                label, pct = cut.status("Cutting the clip" if self.section else "Downloading",
                                        self._clip_length(paths_file))
                self.progress(label, pct)
                continue
            if line.startswith(PROGRESS_PREFIX):
                pct, _, rest = line[len(PROGRESS_PREFIX):].strip().partition("|")
                speed, _, eta = rest.partition("|")
                try:
                    value = float(pct.strip().rstrip("%"))
                except ValueError:
                    continue
                self.progress(f"Downloading  {speed.strip()}  ETA {eta.strip()}", value)
                continue
            if line.startswith("ERROR:"):
                last_error = line
            if "Writing '%(" in line:
                continue  # yt-dlp announcing our --print-to-file, not useful
            if line:
                self.log(line)
        self._finish(proc)
        if self._cancel.is_set():
            raise Cancelled()
        if proc.returncode != 0:
            message = last_error or f"yt-dlp exited with code {proc.returncode}"
            # yt-dlp reports a failed ffmpeg run as "ffmpeg exited with code N".
            # With a hardware encoder that's worth one more try on the CPU.
            if encoder and "ffmpeg exited" in message:
                raise CutFailed(message)
            raise RuntimeError(message)
        try:
            lines = paths_file.read_text(encoding="utf-8").splitlines()
        except OSError:
            lines = []
        files = [Path(p) for p in lines if p.strip()]
        if not files:
            raise RuntimeError("yt-dlp finished but reported no file")
        return files

    def _clip_length(self, paths_file: Path) -> Optional[float]:
        """Seconds in the clip being cut, or None if unknown."""
        if not self.section:
            return None
        end = self.section.end
        try:
            duration = float(duration_file(paths_file).read_text(encoding="utf-8").split()[0])
        except (OSError, ValueError, IndexError):
            duration = None
        if duration is not None:
            end = duration if end is None else min(end, duration)
        return None if end is None else end - self.section.start

    def _convert(self, src: Path, dst: Path, subs: Optional[str] = None) -> None:
        """subs: a subtitle file in dst's folder to burn in, or None."""
        info = probe(self.tools.ffprobe, src)
        kind = "vertical" if info.vertical else "landscape"
        how = ""
        if info.vertical:
            how = ", rotating" if self.settings.vertical == VERTICAL_ROTATE else ", pillarboxing"
        if subs:
            how += f", burning in {subtitles.language_name(self.settings.subs_lang)} subtitles"
        self.log(f"Converting to 1080p50 ({info.width}x{info.height} {kind}{how})")

        def command(encoder: Encoder) -> List[str]:
            extra = {"subs": subs} if subs else {}
            return build_ffmpeg_command(
                self.tools.ffmpeg, src, dst, info, self.settings.vertical, encoder, **extra
            )

        self._encode(command, dst, "Converting", "Converting to 1080p50", info.duration)

    def _burn(self, src: Path, dst: Path, subs: str) -> None:
        """Burn the subtitle file subs (in dst's folder) into src."""
        info = probe(self.tools.ffprobe, src)
        self.log(f"Burning in {subtitles.language_name(self.settings.subs_lang)} subtitles.")

        def command(encoder: Encoder) -> List[str]:
            return build_burn_command(self.tools.ffmpeg, src, dst, subs, encoder)

        self._encode(command, dst, "Burning in subtitles", "Burning in subtitles", info.duration)

    def _encode(
        self, command: Callable[[Encoder], List[str]], dst: Path, verb: str, label: str, duration: float
    ) -> None:
        """Run one ffmpeg encode into dst, on the graphics card if it can,
        falling back to x264. ffmpeg runs in dst's folder, where the
        subtitle file is."""
        encoder = pick_encoder(self.tools.ffmpeg, self.settings.gpu_encode, self.log)
        if self._cancel.is_set():
            raise Cancelled()
        error = self._run_ffmpeg(command(encoder), dst, label, duration)
        if error and encoder.gpu:
            # Drivers can refuse a particular video even when the test
            # encode worked. x264 always works, just slower.
            self.log(f"{verb} with {encoder.label} failed ({error}). Trying again with x264.")
            forget_encoder(self.tools.ffmpeg)
            error = self._run_ffmpeg(command(X264), dst, label, duration)
        if error:
            raise RuntimeError("ffmpeg failed: " + error)
        self.progress("Done", 100.0)

    def _run_ffmpeg(self, cmd: List[str], dst: Path, label: str, duration: float) -> Optional[str]:
        """Run cmd, which writes dst. Returns None on success or a short error."""
        proc = self._popen(cmd, cwd=dst.parent)
        tail: List[str] = []
        state = FfmpegProgress()
        assert proc.stdout is not None
        for line in proc.stdout:
            if self._cancel.is_set():
                break
            line = line.strip()
            if state.feed(line):
                if line.startswith("progress="):
                    self.progress(*state.status(label, duration))
            elif line:
                tail = (tail + [line])[-5:]
        self._finish(proc)
        if self._cancel.is_set():
            dst.unlink(missing_ok=True)
            raise Cancelled()
        if proc.returncode != 0:
            dst.unlink(missing_ok=True)
            return " / ".join(tail) or f"code {proc.returncode}"
        return None


def find_tools() -> Optional[Tools]:
    from .tools import find_tool

    ytdlp, ffmpeg, ffprobe = find_tool("yt-dlp"), find_tool("ffmpeg"), find_tool("ffprobe")
    if not (ytdlp and ffmpeg and ffprobe):
        return None
    return Tools(ytdlp, ffmpeg, ffprobe, find_tool("deno"))


__all__ = ["Job", "Tools", "Cancelled", "Languages", "Section", "find_languages", "find_tools", "parse_section"]
