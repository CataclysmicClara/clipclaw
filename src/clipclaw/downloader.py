"""Run yt-dlp, then optionally convert the result to 1080p50 with ffmpeg."""

from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional

from .settings import QUALITY_MP4, VERTICAL_ROTATE, Settings

OUTPUT_TEMPLATE = "%(title).150B [%(id)s].%(ext)s"
PROGRESS_PREFIX = "RGPROG"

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

TARGET_W, TARGET_H, TARGET_FPS = 1920, 1080, 50

PLUGIN_DIR = Path(__file__).with_name("ytdlp_plugins")

Log = Callable[[str], None]
Progress = Callable[[str, float], None]  # (stage label, percent 0-100)


class Cancelled(Exception):
    pass


def _no_window() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)


@dataclass
class Tools:
    ytdlp: Path
    ffmpeg: Path
    ffprobe: Path
    deno: Optional[Path] = None


# --------------------------------------------------------------------------
# yt-dlp command
# --------------------------------------------------------------------------


def build_ytdlp_command(
    tools: Tools, url: str, settings: Settings, dest_dir: Path, paths_file: Path
) -> List[str]:
    cmd = [
        str(tools.ytdlp),
        "--ignore-config",
        "--no-playlist",
        "--newline",
        "--no-colors",
        "--ffmpeg-location",
        str(tools.ffmpeg.parent),
        "--progress-template",
        f"download:{PROGRESS_PREFIX} %(progress._percent_str)s|%(progress._speed_str)s|%(progress._eta_str)s",
        "--print-to-file",
        "after_move:filepath",
        str(paths_file),
        "-P",
        str(dest_dir),
        "-o",
        OUTPUT_TEMPLATE,
    ]
    if tools.deno:
        cmd += ["--js-runtimes", f"deno:{tools.deno}"]
    # Our own extractors (for sites yt-dlp doesn't handle yet) ship as a
    # yt-dlp plugin folder inside this package.
    if PLUGIN_DIR.is_dir():
        cmd += ["--plugin-dirs", str(PLUGIN_DIR)]
    if settings.convert_1080p50:
        cmd += ["-f", FORMAT_CONVERT, "-S", SORT_CONVERT, "--merge-output-format", "mkv"]
    elif settings.quality == QUALITY_MP4:
        cmd += ["-f", FORMAT_MP4, "--merge-output-format", "mp4", "--remux-video", "mp4"]
    else:
        cmd += ["-f", FORMAT_BEST]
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
    out = subprocess.run(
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
        text=True,
        check=True,
        creationflags=_no_window(),
    ).stdout
    data = json.loads(out)
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not video:
        raise RuntimeError("No video stream found")
    width, height = int(video["width"]), int(video["height"])
    rotation = 0
    for side in video.get("side_data_list", []) or []:
        if "rotation" in side:
            rotation = int(float(side["rotation"]))
    if not rotation and video.get("tags", {}).get("rotate"):
        rotation = int(video["tags"]["rotate"])
    # ffmpeg applies rotation metadata when decoding, so swap the sides here
    # to get the size the filter chain actually sees.
    if abs(rotation) % 180 == 90:
        width, height = height, width
    duration = float(data.get("format", {}).get("duration") or 0)
    has_audio = any(s.get("codec_type") == "audio" for s in streams)
    return VideoInfo(width, height, duration, has_audio)


def video_filter(info: VideoInfo, vertical_mode: str) -> str:
    """Build the -vf chain that turns any input into 1920x1080 at 50 fps.

    Vertical videos are either turned 90 degrees clockwise so they fill the
    frame ("rotate"), or kept upright with black bars at the sides
    ("pillarbox"). Anything that isn't exactly 16:9 after that gets black
    bars rather than being cropped or stretched.
    """
    steps = []
    if info.vertical and vertical_mode == VERTICAL_ROTATE:
        steps.append("transpose=clock")
    steps += [
        f"scale={TARGET_W}:{TARGET_H}:force_original_aspect_ratio=decrease:flags=lanczos",
        f"pad={TARGET_W}:{TARGET_H}:(ow-iw)/2:(oh-ih)/2:color=black",
        "setsar=1",
        f"fps={TARGET_FPS}",
        "format=yuv420p",
    ]
    return ",".join(steps)


def build_ffmpeg_command(
    ffmpeg: Path, src: Path, dst: Path, info: VideoInfo, vertical_mode: str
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
        video_filter(info, vertical_mode),
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        "18",
        "-profile:v",
        "high",
        "-level:v",
        "4.2",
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


def converted_name(src: Path) -> str:
    return f"{src.stem} [1080p50].mp4"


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
                ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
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


# --------------------------------------------------------------------------
# Job runner
# --------------------------------------------------------------------------


class Job:
    """Downloads one URL. Call run() from a worker thread."""

    def __init__(self, tools: Tools, settings: Settings, log: Log, progress: Progress):
        self.tools = tools
        self.settings = settings
        self.log = log
        self.progress = progress
        self._proc: Optional[subprocess.Popen] = None
        self._lock = threading.Lock()
        self._cancel = threading.Event()

    @property
    def cancelled(self) -> bool:
        return self._cancel.is_set()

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

    def _popen(self, cmd: List[str]) -> subprocess.Popen:
        env = os.environ.copy()
        # Make the managed binaries findable even if a flag misses one.
        env["PATH"] = str(self.tools.ffmpeg.parent) + os.pathsep + env.get("PATH", "")
        env["PYTHONIOENCODING"] = "utf-8"
        extra = {} if os.name == "nt" else {"start_new_session": True}
        with self._lock:
            if self._cancel.is_set():
                raise Cancelled()
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                env=env,
                creationflags=_no_window(),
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

    def run(self, url: str) -> List[Path]:
        if self._cancel.is_set():
            raise Cancelled()
        out_dir = Path(self.settings.output_dir).expanduser()
        out_dir.mkdir(parents=True, exist_ok=True)
        # ignore_cleanup_errors: on Windows a file can stay locked for a
        # moment after its process is killed. A leftover temp folder is
        # better than turning a Cancel into a failure.
        with tempfile.TemporaryDirectory(
            prefix=".clipclaw-", dir=out_dir, ignore_cleanup_errors=True
        ) as tmp:
            tmpdir = Path(tmp)
            paths_file = tmpdir / "files.txt"
            # When converting, download into the temp folder so only the
            # finished MP4 lands in the output folder.
            dl_dir = tmpdir if self.settings.convert_1080p50 else out_dir
            files = self._download(url, dl_dir, paths_file)
            if not self.settings.convert_1080p50:
                return files
            results = []
            for i, src in enumerate(files):
                # Convert inside the temp folder, then move the finished
                # file into place, so a crash never leaves a half-written
                # MP4 that looks complete, and an earlier copy is never
                # overwritten.
                part = tmpdir / f"converting-{i}.mp4"
                self._convert(src, part)
                dst = unique_path(out_dir / converted_name(src))
                os.replace(part, dst)
                results.append(dst)
            return results

    def _download(self, url: str, dest: Path, paths_file: Path) -> List[Path]:
        cmd = build_ytdlp_command(self.tools, url, self.settings, dest, paths_file)
        self.log(f"Downloading {url}")
        proc = self._popen(cmd)
        last_error = ""
        assert proc.stdout is not None
        for line in proc.stdout:
            if self._cancel.is_set():
                break
            line = line.rstrip()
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
            if "%(filepath)s" in line:
                continue  # yt-dlp announcing our --print-to-file, not useful
            if line:
                self.log(line)
        self._finish(proc)
        if self._cancel.is_set():
            raise Cancelled()
        if proc.returncode != 0:
            raise RuntimeError(last_error or f"yt-dlp exited with code {proc.returncode}")
        try:
            lines = paths_file.read_text(encoding="utf-8").splitlines()
        except OSError:
            lines = []
        files = [Path(p) for p in lines if p.strip()]
        if not files:
            raise RuntimeError("yt-dlp finished but reported no file")
        return files

    def _convert(self, src: Path, dst: Path) -> None:
        info = probe(self.tools.ffprobe, src)
        kind = "vertical" if info.vertical else "landscape"
        how = ""
        if info.vertical:
            how = ", rotating" if self.settings.vertical == VERTICAL_ROTATE else ", pillarboxing"
        self.log(f"Converting to 1080p50 ({info.width}x{info.height} {kind}{how})")
        cmd = build_ffmpeg_command(self.tools.ffmpeg, src, dst, info, self.settings.vertical)
        proc = self._popen(cmd)
        tail: List[str] = []
        assert proc.stdout is not None
        for line in proc.stdout:
            if self._cancel.is_set():
                break
            line = line.strip()
            match = re.match(r"out_time_(?:us|ms)=(\d+)", line)
            if match and info.duration > 0:
                seconds = int(match.group(1)) / 1_000_000
                self.progress("Converting to 1080p50", min(100.0, seconds / info.duration * 100))
            elif "=" not in line and line:
                tail = (tail + [line])[-5:]
        self._finish(proc)
        if self._cancel.is_set():
            dst.unlink(missing_ok=True)
            raise Cancelled()
        if proc.returncode != 0:
            dst.unlink(missing_ok=True)
            raise RuntimeError("ffmpeg failed: " + (" / ".join(tail) or f"code {proc.returncode}"))
        self.progress("Done", 100.0)


def find_tools() -> Optional[Tools]:
    from .tools import find_tool

    ytdlp, ffmpeg, ffprobe = find_tool("yt-dlp"), find_tool("ffmpeg"), find_tool("ffprobe")
    if not (ytdlp and ffmpeg and ffprobe):
        return None
    return Tools(ytdlp, ffmpeg, ffprobe, find_tool("deno"))


__all__ = ["Job", "Tools", "Cancelled", "find_tools"]
