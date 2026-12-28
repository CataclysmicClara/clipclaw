"""Live stream recording: the yt-dlp command, the log while waiting for a
stream, Stop recording and picking up the file however the recording ends."""

import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from clipclaw import downloader
from clipclaw.downloader import (
    Cancelled,
    Job,
    Tools,
    build_ytdlp_command,
    no_av1,
    recording_status,
)
from clipclaw.settings import Settings

FAKE = Path(sys.executable)
TOOLS = Tools(Path("yt-dlp"), Path("/bin/ffmpeg"), Path("/bin/ffprobe"))


def _cmd(tmp_path, live=True, **settings):
    s = Settings(output_dir=str(tmp_path), **settings)
    section = downloader.Section(10, 20)
    return build_ytdlp_command(
        TOOLS, "https://example.com/live", s, tmp_path, tmp_path / "files.txt", section,
        subs_dir=tmp_path / "subs", live=live,
    )


def test_live_always_records_mpegts_without_fixups(tmp_path):
    cmd = _cmd(tmp_path, convert_1080p50=False, burn_subs=True)
    assert "--hls-use-mpegts" in cmd
    assert cmd[cmd.index("--fixup") + 1] == "never"
    # No cutting, subtitles, remuxing or audio extraction while recording.
    for flag in ("--download-sections", "--write-subs", "--remux-video", "-x", "--live-from-start",
                 "--wait-for-video"):
        assert flag not in cmd


def test_live_from_start_and_wait(tmp_path):
    cmd = _cmd(tmp_path, live_from_start=True, live_wait=True)
    assert "--live-from-start" in cmd
    # MIN-MAX both 30, so it checks every 30 seconds even when the site
    # says the stream starts hours from now.
    assert cmd[cmd.index("--wait-for-video") + 1] == "30-30"


def test_live_audio_only_records_the_stream_and_converts_later(tmp_path):
    cmd = _cmd(tmp_path, audio_only=True)
    assert "-x" not in cmd and "--audio-format" not in cmd
    assert cmd[cmd.index("-f") + 1] == "ba/b"


def test_not_live_is_unchanged(tmp_path):
    cmd = _cmd(tmp_path, live=False, live_from_start=True, live_wait=True)
    for flag in ("--hls-use-mpegts", "--live-from-start", "--wait-for-video", "--fixup"):
        assert flag not in cmd
    assert "--download-sections" in cmd


def test_no_av1_rules_out_av1_first():
    assert no_av1("bv*+ba/b") == "bv*[vcodec!^=?av01]+ba/b[vcodec!^=?av01]/bv*+ba/b"
    assert no_av1("bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]") == (
        "bv*[vcodec!^=?av01][ext=mp4]+ba[ext=m4a]/b[vcodec!^=?av01][ext=mp4]/bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]"
    )


def test_recording_status():
    assert recording_status(754, 85.2 * 1024 * 1024) == "Recording  12:34  85.2 MB"
    assert recording_status(None, None) == "Recording"
    assert recording_status(3725, 0) == "Recording  1:02:05"


# A stand-in for yt-dlp waiting for a stream: it looks the link up twice
# with nothing to show, then starts "recording" into a .part file and runs
# until it's stopped, or exits on its own with ARGV[1] == "end".
WAITER = r"""
import sys, time
dest = sys.argv[2]
for attempt in range(2):
    print("[generic] Extracting URL: https://example.com/live", flush=True)
    print("WARNING: Release time of video is not known", flush=True)
    print("[wait] Waiting for 00:00:30 - Press Ctrl+C to try now", flush=True)
    for left in (2, 1):
        print(f"[wait] Remaining time until next attempt: 00:00:{left:02d}   ", end="\r", flush=True)
    print("[wait] Wait period ended", flush=True)
print("[generic] Extracting URL: https://example.com/live", flush=True)
print("[download] Destination: " + dest, flush=True)
with open(dest + ".part", "wb") as f:
    f.write(b"not really a video")
    f.flush()
    print("out_time_us=5000000", flush=True)
    print("total_size=2048", flush=True)
    print("progress=continue", flush=True)
    if sys.argv[1] == "end":
        print("ERROR: Connection dropped", flush=True)
        sys.exit(1)
    while True:
        time.sleep(0.2)
"""


def _live_job(tmp_path, monkeypatch, mode, **settings):
    dest = tmp_path / "Stream [abc].mp4"
    monkeypatch.setattr(
        downloader, "build_ytdlp_command",
        lambda *a, **k: [sys.executable, "-c", WAITER, mode, str(dest)],
    )
    logs, progress, rec = [], [], []
    job = Job(
        Tools(FAKE, FAKE, FAKE),  # "ffprobe" can't read anything: names stay as they are
        Settings(output_dir=str(tmp_path), live_wait=True, **settings),
        log=logs.append,
        progress=lambda label, pct: progress.append(label),
        live=True,
        recording=rec.append,
    )
    return job, logs, progress, rec


def _run_in_thread(job):
    result = {}

    def work():
        try:
            result["files"] = job.run("https://example.com/live")
        except Exception as exc:
            result["error"] = exc

    t = threading.Thread(target=work, daemon=True)
    t.start()
    return t, result


def _wait_for(check, timeout=20):
    deadline = time.time() + timeout
    while not check():
        assert time.time() < deadline, "timed out"
        time.sleep(0.05)


def test_stop_recording_keeps_the_file(tmp_path, monkeypatch):
    job, logs, progress, rec = _live_job(tmp_path, monkeypatch, "run")
    t, result = _run_in_thread(job)
    _wait_for(lambda: any(p.startswith("Recording") for p in progress))
    job.stop_recording()
    t.join(20)
    assert result.get("files") == [tmp_path / "Stream [abc].mp4"], result
    assert job.stopped
    assert rec == [True, False]
    # The countdown goes to the status line, never the log.
    assert "Waiting for the stream to start. Next check in 00:00:02" in progress
    assert not any("Remaining time" in line for line in logs)
    # The first lookup shows. The repeats that found nothing are dropped,
    # and the one that found the stream shows.
    assert sum("Extracting URL" in line for line in logs) == 2
    assert sum("Release time" in line for line in logs) == 1
    assert "The stream hasn't started yet. Waiting for it." in logs
    assert "Recording  0:05  2.0 KB" in progress
    assert logs[-1] == "Stopped recording."
    # Stop is for this recording only: nothing else starts after it.
    with pytest.raises(Cancelled):
        job.run("https://example.com/next")


def test_cancel_keeps_the_recording_too(tmp_path, monkeypatch):
    job, logs, progress, _ = _live_job(tmp_path, monkeypatch, "run")
    t, result = _run_in_thread(job)
    _wait_for(lambda: any(p.startswith("Recording") for p in progress))
    job.cancel()
    t.join(20)
    assert isinstance(result.get("error"), Cancelled)
    assert (tmp_path / "Stream [abc].mp4").is_file()
    assert logs[-1] == f"Kept the recording: {tmp_path / 'Stream [abc].mp4'}"


def test_dropped_connection_keeps_what_was_recorded(tmp_path, monkeypatch):
    job, logs, _, _ = _live_job(tmp_path, monkeypatch, "end")
    files = job.run("https://example.com/live")
    assert files == [tmp_path / "Stream [abc].mp4"]
    assert not job.stopped
    assert "The recording ended early (ERROR: Connection dropped). Kept what was recorded." in logs


def test_stop_before_the_stream_starts(tmp_path, monkeypatch):
    monkeypatch.setattr(
        downloader, "build_ytdlp_command",
        lambda *a, **k: [sys.executable, "-c",
                         "import time\nprint('[wait] Waiting for 00:00:30', flush=True)\ntime.sleep(60)"],
    )
    logs = []
    job = Job(Tools(FAKE, FAKE, FAKE), Settings(output_dir=str(tmp_path), live_wait=True),
              log=logs.append, progress=lambda *a: None, live=True)
    t, result = _run_in_thread(job)
    _wait_for(lambda: "The stream hasn't started yet. Waiting for it." in logs)
    job.stop_recording()
    t.join(20)
    assert result.get("files") == []
    assert logs[-1] == "Stopped before anything was recorded."


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="needs ffmpeg")
def test_stopped_recording_from_the_start_is_joined_and_named_ts(tmp_path):
    """Stopped before yt-dlp could join them: the video and audio .part
    files become one MKV. A lone MPEG-TS .part file becomes .ts."""
    ffmpeg, ffprobe = Path(shutil.which("ffmpeg")), Path(shutil.which("ffprobe"))

    def make(name, *args):
        subprocess.run([str(ffmpeg), "-v", "error", "-y", *args, "-t", "1", str(tmp_path / name)], check=True)

    make("v.mp4", "-f", "lavfi", "-i", "testsrc=size=160x90:rate=25", "-c:v", "libx264")
    make("a.m4a", "-f", "lavfi", "-i", "sine", "-c:a", "aac")
    video = tmp_path / "Show [abc].f299.mp4"
    audio = tmp_path / "Show [abc].f140.mp4"
    (tmp_path / "v.mp4").rename(video.with_name(video.name + ".part"))
    (tmp_path / "a.m4a").rename(audio.with_name(audio.name + ".part"))
    (tmp_path / (video.name + ".part-Frag7")).write_bytes(b"x")
    job = Job(Tools(FAKE, ffmpeg, ffprobe), Settings(output_dir=str(tmp_path)),
              log=lambda m: None, progress=lambda *a: None, live=True)
    files = job._collect_recording([video, audio], [])
    assert files == [tmp_path / "Show [abc].mkv"]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["Show [abc].mkv"]

    make("t.ts", "-f", "lavfi", "-i", "testsrc=size=160x90:rate=25", "-c:v", "libx264", "-f", "mpegts")
    dest = tmp_path / "Live [xyz].mp4"
    (tmp_path / "t.ts").rename(dest.with_name(dest.name + ".part"))
    assert job._collect_recording([dest], []) == [tmp_path / "Live [xyz].ts"]


def test_live_settings_default_off():
    s = Settings()
    assert (s.live_from_start, s.live_wait, s.live_convert) == (False, False, False)


def test_live_stream_rows_only_make_the_window_taller(tmp_path, monkeypatch):
    """Ticking Live stream folds its rows out below the options: nothing
    above moves and the window doesn't get wider, at any text size."""
    tk = pytest.importorskip("tkinter")
    monkeypatch.setenv("CLIPCLAW_CONFIG_DIR", str(tmp_path))
    from clipclaw import gui

    for scaling in (1.333, 2.0):
        try:
            root = tk.Tk()
        except tk.TclError:
            pytest.skip("no display")
        try:
            root.tk.call("tk", "scaling", scaling)
            app = gui.App(root)
            above = [app.rotate_rb, app.pillar_rb, app.best_rb, app.mp4_rb, app.mp3_rb, app.m4a_rb]

            def layout():
                root.update()
                return root.winfo_width(), [(w.winfo_rootx(), w.winfo_rooty()) for w in above]

            width, places = layout()
            height = app.main.winfo_reqheight()
            app.live_var.set(True)
            app._toggle_live()
            assert layout() == (width, places)
            # The window itself may not be resized yet on a CI desktop, so
            # check what the window asks for.
            assert app.main.winfo_reqheight() > height
            for label in (app.live_hint, app.live_note):
                assert label.winfo_reqwidth() <= app.opt_box.winfo_width()
            app.live_var.set(False)
            app._toggle_live()
            assert layout() == (width, places)
        finally:
            root.destroy()


# ---------------------------------------------------------------- blocks

needs_ffmpeg = pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="needs ffmpeg"
)


def test_blocks_send_the_recording_to_clipclaw(tmp_path):
    s = Settings(output_dir=str(tmp_path), live_split=True)
    cmd = build_ytdlp_command(TOOLS, "https://example.com/live", s, tmp_path, tmp_path / "files.txt",
                              live=True, to_stdout=True)
    assert cmd[cmd.index("-o") + 1] == "-"
    assert "-P" not in cmd  # yt-dlp warns that it does nothing then
    # ffmpeg's progress can't go to stdout: that's the recording.
    assert any("-progress pipe:2" in a for a in cmd)
    i = cmd.index("before_dl:%(title)S [%(id)S]")
    assert cmd[i + 1] == str(tmp_path / "name.txt")
    assert "--hls-use-mpegts" in cmd and "--fixup" in cmd
    # Without blocks, nothing changes.
    plain = build_ytdlp_command(TOOLS, "https://example.com/live", s, tmp_path, tmp_path / "files.txt",
                                live=True)
    assert plain[plain.index("-o") + 1] == downloader.OUTPUT_TEMPLATE
    assert not any("pipe:2" in a for a in plain)


def test_block_minutes_setting():
    assert (Settings().live_split, Settings().live_split_minutes) == (False, 10)
    assert Settings(live_split_minutes=0).live_split_minutes == 10
    assert Settings(live_split_minutes=721).live_split_minutes == 10
    assert Settings(live_split_minutes=720).live_split_minutes == 720


def test_block_names(tmp_path):
    base = tmp_path / "Show [abc]"
    for n in ("001", "002", "010", "1000"):
        (tmp_path / f"Show [abc] {n}.ts").write_bytes(b"x")
    (tmp_path / "Show [abc] notes.ts").write_bytes(b"x")
    assert [p.name for p in downloader.block_files(base, ".ts")] == [
        "Show [abc] 001.ts", "Show [abc] 002.ts", "Show [abc] 010.ts", "Show [abc] 1000.ts",
    ]
    # A second recording of the same stream never overwrites the first.
    assert downloader.free_block_base(tmp_path, "Show [abc]") == tmp_path / "Show [abc] (2)"
    assert downloader.free_block_base(tmp_path, "Other [xyz]") == tmp_path / "Other [xyz]"
    # % in a name is a number to fill in for ffmpeg, so it's doubled.
    cmd = downloader.build_segment_command(Path("ffmpeg"), "pipe:0", tmp_path / "100% [x]", ".ts", 600)
    assert cmd[-1] == str(tmp_path / "100%% [x]") + " %03d.ts"
    assert cmd[cmd.index("-segment_time") + 1] == "600"
    assert cmd[cmd.index("-c") + 1] == "copy"


def _make_stream(path, seconds=12):
    """An MPEG-TS stream with a keyframe every second and B-frames, like a
    live stream. The B-frames store each picture a little ahead of when
    it's shown, which is what puts sound from before a block's first
    picture into the block when the segment muxer cuts it."""
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y",
         "-f", "lavfi", "-i", "testsrc=size=160x90:rate=25",
         "-f", "lavfi", "-i", "sine=sample_rate=48000",
         "-t", str(seconds), "-c:v", "libx264", "-preset", "ultrafast", "-bf", "2", "-g", "25", "-sc_threshold", "0",
         "-c:a", "aac", "-f", "mpegts", str(path)],
        check=True,
    )


def _packets(path, stream):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", stream,
         "-show_entries", "packet=pts,duration,flags", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout
    return [line.split(",") for line in out.split() if line]


def _times(path, stream):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", stream,
         "-show_entries", "packet=pts_time,duration_time,flags", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout
    rows = [line.split(",")[:3] for line in out.split() if line]
    return [(float(pts), float(dur), flags) for pts, dur, flags in rows]


AAC_FRAME = 1024 / 48000


def _check_blocks_line_up(blocks, source):
    """Laid end to end by their pictures, as an editor lays clips on a
    timeline, the finished blocks hold every picture of source and every
    bit of its sound from the first picture on, once each, with no gap.
    Each block starts with a keyframe, and its sound starts with it, at
    most one AAC frame later."""
    sv, sa = _times(source, "v"), _times(source, "a")
    first_picture = min(p for p, _, _ in sv)
    timeline = 0.0
    sound_end = None
    pictures = sounds = 0
    for b in blocks:
        v, a = _times(b, "v"), _times(b, "a")
        assert "K" in v[0][2], f"{b.name} doesn't start on a keyframe"
        start = min(p for p, _, _ in v)
        lead = a[0][0] - start
        assert -0.001 <= lead < AAC_FRAME + 0.001, f"{b.name}'s sound starts {lead:.4f}s from its picture"
        if sound_end is not None:
            assert abs(timeline + lead - sound_end) < 0.002, f"gap or overlap in the sound before {b.name}"
        # Counted from the number of AAC frames: ffprobe shortens the last
        # one of an MP4 by the gap before the first.
        sound_end = timeline + lead + len(a) * AAC_FRAME
        timeline += max(p + d for p, d, _ in v) - start
        pictures += len(v)
        sounds += len(a)
    assert pictures == len(sv)
    assert sounds == len([p for p in sa if p[0] >= first_picture])
    assert abs(timeline - (max(p + d for p, d, _ in sv) - first_picture)) < 0.002


# A stand-in for yt-dlp writing a recording to its output: it says what
# the stream is called, then sends a TS file in pieces. With ARGV[3] ==
# "end" it stops at the end of the file, otherwise it waits to be stopped.
STREAMER = r"""
import sys, time
src, name_file, mode = sys.argv[1], sys.argv[2], sys.argv[3]
open(name_file, "w", encoding="utf-8").write("Stream 100% [abc]\n")
print("[info] abc: Downloading 1 format(s): 0", file=sys.stderr, flush=True)
print("[download] Destination: -", file=sys.stderr, flush=True)
data = open(src, "rb").read()
for i in range(0, len(data), 188 * 200):
    sys.stdout.buffer.write(data[i:i + 188 * 200])
    sys.stdout.buffer.flush()
if "noisy" in mode:
    # What yt-dlp's ffmpeg says about a Twitch ad's pictures.
    for i in range(50):
        print("[NULL @ 00000231dc5149c0] illegal memory management control operation 32",
              file=sys.stderr, flush=True)
        print("    Last message repeated 2 times", file=sys.stderr, flush=True)
        print("[h264 @ 0x55d0c1a2b3c0] reference count 3 overflow", file=sys.stderr, flush=True)
print("out_time_us=12000000", file=sys.stderr, flush=True)
print("total_size=%d" % len(data), file=sys.stderr, flush=True)
print("progress=continue", file=sys.stderr, flush=True)
if mode.startswith("end"):
    sys.exit(0)
while True:
    time.sleep(0.2)
"""


def _block_job(tmp_path, monkeypatch, mode, **settings):
    ffmpeg, ffprobe = Path(shutil.which("ffmpeg")), Path(shutil.which("ffprobe"))
    source = tmp_path / "source.ts"
    _make_stream(source)
    out = tmp_path / "out"
    out.mkdir()

    def command(tools, url, s, dest, paths_file, **kw):
        assert kw.get("to_stdout")
        return [sys.executable, "-c", STREAMER, str(source), str(downloader.name_file(paths_file)), mode]

    monkeypatch.setattr(downloader, "build_ytdlp_command", command)
    logs, progress = [], []
    job = Job(Tools(FAKE, ffmpeg, ffprobe),
              Settings(output_dir=str(out), live_split=True, live_split_minutes=1, **settings),
              log=logs.append, progress=lambda label, pct: progress.append(label), live=True)
    # Blocks of 4 seconds, so the 12-second stream makes three.
    monkeypatch.setattr(job, "_block_seconds", lambda: 4)
    return job, source, out, logs, progress


@needs_ffmpeg
def test_blocks_are_saved_while_recording(tmp_path, monkeypatch):
    job, source, out, logs, progress = _block_job(tmp_path, monkeypatch, "end")
    files = job.run("https://example.com/live")
    assert [f.name for f in files] == ["Stream 100% [abc] 001.mp4", "Stream 100% [abc] 002.mp4",
                                       "Stream 100% [abc] 003.mp4"]
    assert sorted(p.name for p in out.iterdir()) == [f.name for f in files]
    _check_blocks_line_up(files, source)
    assert "Saving it in 0-minute blocks: Stream 100% [abc] 001.mp4, Stream 100% [abc] 002.mp4 and so on." in logs
    assert "Saved 3 blocks." in logs
    assert not any("Destination: -" in line for line in logs)
    assert "Recording  0:12  " in progress[-2]
    assert progress[-1] == "Finishing the blocks"


@needs_ffmpeg
def test_blocks_can_stay_mpegts(tmp_path, monkeypatch):
    job, source, out, logs, _ = _block_job(tmp_path, monkeypatch, "end", live_mp4=False)
    files = job.run("https://example.com/live")
    assert [f.name for f in files] == [f"Stream 100% [abc] 00{n}.ts" for n in (1, 2, 3)]
    assert sorted(p.name for p in out.iterdir()) == [f.name for f in files]
    _check_blocks_line_up(files, source)


@needs_ffmpeg
def test_stop_recording_keeps_the_blocks(tmp_path, monkeypatch):
    job, source, out, logs, _ = _block_job(tmp_path, monkeypatch, "run")
    t, result = _run_in_thread(job)
    _wait_for(lambda: any(p.name.endswith("003.part.ts") for p in out.iterdir()))
    time.sleep(0.5)
    job.stop_recording()
    t.join(30)
    files = result.get("files")
    assert files and [f.suffix for f in files] == [".mp4"] * 3, result
    _check_blocks_line_up(files, source)
    assert logs[-1] == "Stopped recording."


@needs_ffmpeg
def test_cancel_leaves_the_blocks_for_convert_leftovers(tmp_path, monkeypatch):
    job, source, out, logs, _ = _block_job(tmp_path, monkeypatch, "run")
    t, result = _run_in_thread(job)
    _wait_for(lambda: any(p.name.endswith("003.part.ts") for p in out.iterdir()))
    time.sleep(0.5)
    job.cancel()
    t.join(30)
    assert isinstance(result.get("error"), downloader.Cancelled), result
    left = sorted(p.name for p in out.iterdir() if p.is_file())
    assert left and left[-1].endswith("003.part.ts"), left
    assert any("Convert leftover recordings" in line for line in logs)
    # Convert leftover recordings finishes them, so they still line up.
    again = Job(job.tools, Settings(output_dir=str(out)), log=logs.append, progress=lambda *a: None)
    files = again.convert_leftovers()
    assert [f.name for f in files] == [f"Stream 100% [abc] 00{n}.mp4" for n in (1, 2, 3)]
    assert sorted(p.name for p in out.iterdir() if p.is_file()) == [f.name for f in files]
    _check_blocks_line_up(files, source)


@needs_ffmpeg
def test_blocks_are_converted_one_by_one(tmp_path, monkeypatch):
    job, source, out, logs, _ = _block_job(
        tmp_path, monkeypatch, "end", live_convert=True, convert_1080p50=False,
    )
    files = job.run("https://example.com/live")
    assert [f.name for f in files] == [f"Stream 100% [abc] 00{n}.mp4" for n in (1, 2, 3)]
    assert sorted(p.name for p in out.iterdir()) == [f.name for f in files]


@needs_ffmpeg
def test_recording_from_the_start_is_cut_into_blocks_when_it_ends(tmp_path):
    ffmpeg, ffprobe = Path(shutil.which("ffmpeg")), Path(shutil.which("ffprobe"))
    source = tmp_path / "source.ts"
    _make_stream(source)
    rec = tmp_path / "Show [abc].ts"
    shutil.copy(source, rec)
    logs = []
    job = Job(Tools(FAKE, ffmpeg, ffprobe),
              Settings(output_dir=str(tmp_path), live_split=True, live_from_start=True),
              log=logs.append, progress=lambda *a: None, live=True)
    job._block_seconds = lambda: 4
    tmpdir = tmp_path / "tmp"
    tmpdir.mkdir()
    blocks = job._split_recording(rec, tmpdir)
    assert [b.name for b in blocks] == [f"Show [abc] 00{n}.mp4" for n in (1, 2, 3)]
    assert not rec.exists()
    assert not list(tmp_path.glob("*.part.ts"))
    _check_blocks_line_up(blocks, source)
    # ffmpeg can't read it: the recording is kept whole.
    bad = tmp_path / "Bad [xyz].ts"
    bad.write_bytes(b"not a video")
    assert job._split_recording(bad, tmpdir) == [bad]
    assert bad.exists() and not list(tmp_path.glob("Bad [[]xyz[]] 0*"))
    assert logs[-1].startswith("Couldn't cut the recording into blocks")


@needs_ffmpeg
def test_convert_leftover_recordings(tmp_path):
    ffmpeg, ffprobe = Path(shutil.which("ffmpeg")), Path(shutil.which("ffprobe"))
    source = tmp_path / "source.ts"
    _make_stream(source)
    out = tmp_path / "out"
    out.mkdir()
    # Blocks the segment muxer wrote, never finished; a whole recording;
    # yt-dlp's unfinished file; and things that aren't recordings.
    subprocess.run(downloader.build_segment_command(ffmpeg, str(source), out / "Show | x", ".part.ts", 4),
                   check=True, capture_output=True)
    shutil.copy(source, out / "Whole [a].ts")
    shutil.copy(source, out / "Cut off [b].mp4.part")
    (out / "notes.ts").write_text("not a video")
    (out / "Done [c].mp4").write_bytes(b"x")
    blocks, whole = downloader.find_leftovers(out, ffprobe)
    assert {k.name: [p.name for p in v] for k, v in blocks.items()} == {
        "Show | x": [f"Show | x 00{n}.part.ts" for n in (1, 2, 3)]}
    assert [p.name for p in whole] == ["Cut off [b].mp4.part", "Whole [a].ts"]

    logs = []
    job = Job(Tools(FAKE, ffmpeg, ffprobe), Settings(output_dir=str(out)), log=logs.append,
              progress=lambda *a: None)
    files = job.convert_leftovers()
    assert [f.name for f in files] == [
        "Show | x 001.mp4", "Show | x 002.mp4", "Show | x 003.mp4", "Cut off [b].mp4", "Whole [a].mp4"]
    _check_blocks_line_up(files[:3], source)
    assert sorted(p.name for p in out.iterdir() if p.is_file()) == sorted(
        [f.name for f in files] + ["notes.ts", "Done [c].mp4"])
    assert job.convert_leftovers() == []
    assert logs[-1] == f"No leftover recordings in {out}."


def test_blocks_are_mp4_by_default():
    assert Settings().live_mp4 is True


def test_block_minutes_box(tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")
    monkeypatch.setenv("CLIPCLAW_CONFIG_DIR", str(tmp_path))
    from clipclaw import gui, settings as settings_mod

    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("no display")
    try:
        app = gui.App(root)
        assert app.live_minutes_box.instate(["disabled"])
        app.live_split_var.set(True)
        app.live_minutes_var.set("30")
        app._on_option_change()
        assert app.live_minutes_box.instate(["!disabled"])
        saved = settings_mod.load()
        assert (saved.live_split, saved.live_split_minutes) == (True, 30)
        # Not a number of minutes it can use: back to the last good one.
        for bad in ("", "abc", "0", "721"):
            app.live_minutes_var.set(bad)
            app._on_option_change()
            assert app.live_minutes_var.get() == "30"
        assert settings_mod.load().live_split_minutes == 30
    finally:
        root.destroy()


NOISE_LINE = ("ffmpeg found pictures in the stream it can't read. On Twitch that's an ad break. "
              "ClipClaw puts an \"Ad Removed\" screen over them, and leaves ffmpeg's messages "
              "about them out of this log.")


@needs_ffmpeg
def test_blocks_get_a_screen_over_an_ad_break_and_no_ffmpeg_messages(tmp_path, monkeypatch):
    from test_tsclean import _decode_errors, _levels, _make_ad_break

    job, source, out, logs, _ = _block_job(tmp_path, monkeypatch, "end noisy", live_join=True)
    parts = tmp_path / "parts"
    parts.mkdir()
    shutil.copy(_make_ad_break(parts), source)
    files = job.run("https://example.com/live")
    assert [f.name for f in files] == ["Stream 100% [abc] 001.mp4", "Stream 100% [abc] 002.mp4",
                                       "Stream 100% [abc] 003.mp4", "Stream 100% [abc].mp4"]
    assert all(_decode_errors(f) == 0 for f in files)
    # The joined file has the stream's pictures at the times they had, and
    # the screen in the ad's place.
    joined = files[-1]
    was, now = _times(source, "v"), sorted(_times(joined, "v"))
    first = min(p for p, _, _ in was)
    assert abs(max(p for p, _, _ in was) - first - now[-1][0]) < 0.001
    dark = [p for (p, _, _), level in zip(now, _levels(joined)) if level < 40]
    assert abs(dark[0] - 4.02) < 0.05 and abs(dark[-1] - 7.0) < 0.05
    assert sum(len(_times(f, "v")) for f in files[:-1]) == len(now)
    assert logs.count(NOISE_LINE) == 1, "\n".join(logs)
    assert not any("@ 0" in line or "Last message repeated" in line for line in logs)
    assert ("Put an \"Ad Removed\" screen over pictures that can't be shown, from 0:04 to 0:07 "
            "in the recording. On Twitch that's an ad break.") in logs


@needs_ffmpeg
def test_a_whole_recording_is_cleaned_when_it_ends(tmp_path):
    from test_tsclean import _decode_errors, _make_ad_break

    ffmpeg, ffprobe = Path(shutil.which("ffmpeg")), Path(shutil.which("ffprobe"))
    rec = tmp_path / "Show [abc].ts"
    shutil.copy(_make_ad_break(tmp_path), rec)
    logs, progress = [], []
    job = Job(Tools(FAKE, ffmpeg, ffprobe), Settings(output_dir=str(tmp_path)),
              log=logs.append, progress=lambda label, pct: progress.append(label), live=True)
    tmpdir = tmp_path / "tmp"
    tmpdir.mkdir()
    assert job._clean_recording(rec, tmpdir) == rec
    assert _decode_errors(rec) == 0
    assert progress == ["Checking the pictures of Show [abc].ts"]
    assert logs[-1].startswith("Put an \"Ad Removed\" screen over pictures that can't be shown, from 0:04 to 0:07")
    assert list(tmpdir.iterdir()) == []
    # A clean recording is left exactly as it was.
    plain = tmp_path / "Plain [x].ts"
    _make_stream(plain, seconds=3)
    before = plain.read_bytes()
    job._clean_recording(plain, tmpdir)
    assert plain.read_bytes() == before
    # Other files are left alone.
    mp4 = tmp_path / "Other [y].mp4"
    mp4.write_bytes(b"x")
    assert job._clean_recording(mp4, tmpdir) == mp4


# ---------------------------------------------------------------- joining

def _check_joined(joined, source):
    """joined holds every picture of source from the first one on, and
    every bit of its sound from there, at the same times counted from
    that first picture, with no gap or overlap at the joins."""
    sv, sa = _times(source, "v"), _times(source, "a")
    jv, ja = _times(joined, "v"), _times(joined, "a")
    first = min(p for p, _, _ in sv)
    want_v = sorted(round(p - first, 3) for p, _, _ in sv)
    got_v = sorted(round(p, 3) for p, _, _ in jv)
    assert got_v == want_v
    want_a = [round(p - first, 3) for p, _, _ in sa if p >= first - 0.0005]
    assert [round(p, 3) for p, _, _ in ja] == want_a
    assert "K" in jv[0][2]


def test_joined_names(tmp_path):
    assert downloader.joined_name(Path("Stream 100% [abc] 001.mp4")) == "Stream 100% [abc].mp4"
    assert downloader.joined_name(Path("Show 2024 [x] 012 [1080p50].mp4")) == "Show 2024 [x] [1080p50].mp4"
    assert downloader.joined_name(Path("Talk [y] 001.mp3")) == "Talk [y].mp3"
    # MPEG-TS blocks join into an MP4.
    assert downloader.joined_name(Path("Live 100 [z] 001.ts")) == "Live 100 [z].mp4"
    assert Settings().live_join is False


def test_concat_list_quotes_names(tmp_path):
    listfile = tmp_path / "list.txt"
    downloader.write_concat_list([(tmp_path / "it's 001.mp4", 4.0), (tmp_path / "b 002.mp4", None)], listfile)
    assert listfile.read_text(encoding="utf-8").splitlines() == [
        "file '" + str(tmp_path.resolve() / "it") + "'\\''s 001.mp4'", "duration 4.000000",
        "file '" + str(tmp_path.resolve() / "b 002.mp4") + "'"]


@needs_ffmpeg
def test_blocks_are_joined_into_one_file(tmp_path, monkeypatch):
    job, source, out, logs, progress = _block_job(tmp_path, monkeypatch, "end", live_join=True)
    files = job.run("https://example.com/live")
    assert [f.name for f in files] == [f"Stream 100% [abc] 00{n}.mp4" for n in (1, 2, 3)] + [
        "Stream 100% [abc].mp4"]
    assert sorted(p.name for p in out.iterdir()) == sorted(f.name for f in files)
    # The blocks are kept as they were, and the joined file is exact.
    _check_blocks_line_up(files[:3], source)
    _check_joined(files[3], source)
    assert "Joining the 3 blocks into Stream 100% [abc].mp4." in logs
    assert logs[-1] == "Joined the blocks into Stream 100% [abc].mp4."
    assert "Joining the blocks" in " ".join(progress)


@needs_ffmpeg
def test_mpegts_blocks_join_into_an_mp4_that_isnt_a_leftover(tmp_path, monkeypatch):
    job, source, out, logs, _ = _block_job(tmp_path, monkeypatch, "end", live_join=True, live_mp4=False)
    files = job.run("https://example.com/live")
    assert [f.name for f in files] == [f"Stream 100% [abc] 00{n}.ts" for n in (1, 2, 3)] + [
        "Stream 100% [abc].mp4"]
    _check_joined(files[3], source)
    _, whole = downloader.find_leftovers(out, job.tools.ffprobe)
    assert files[3] not in whole


@needs_ffmpeg
def test_the_joined_file_is_converted_like_the_blocks(tmp_path, monkeypatch):
    """Joined before converting, then converted once, so the sound has no
    encoder gaps at the joins."""
    job, source, out, logs, _ = _block_job(
        tmp_path, monkeypatch, "end", live_join=True, live_convert=True, audio_only=True,
    )
    files = job.run("https://example.com/live")
    assert [f.name for f in files] == [f"Stream 100% [abc] 00{n}.mp3" for n in (1, 2, 3)] + [
        "Stream 100% [abc].mp3"]
    assert sorted(p.name for p in out.iterdir()) == sorted(f.name for f in files)
    a = _times(files[3], "a")
    steps = {round(b[0] - x[0], 4) for x, b in zip(a, a[1:])}
    assert steps == {round(1152 / 48000, 4)}


@needs_ffmpeg
def test_one_block_or_mixed_blocks_arent_joined(tmp_path, monkeypatch):
    job, source, out, logs, _ = _block_job(tmp_path, monkeypatch, "end", live_join=True)
    tmpdir = tmp_path / "tmp"
    tmpdir.mkdir()
    a, b = out / "Show [x] 001.mp4", out / "Show [x] 002.ts"
    shutil.copy(source, a)
    shutil.copy(source, b)
    assert job._join_blocks([a], tmpdir) is None
    assert logs[-1] == "Only one block, so there's nothing to join."
    assert job._join_blocks([a, b], tmpdir) is None
    assert logs[-1] == ("Couldn't join the blocks: they aren't all the same kind of file. "
                        "The blocks are kept.")
    # ffmpeg can't read them: the blocks are kept, nothing else is left.
    c, d = out / "Bad [y] 001.mp4", out / "Bad [y] 002.mp4"
    c.write_bytes(b"not a video")
    d.write_bytes(b"not a video")
    assert job._join_blocks([c, d], tmpdir) is None
    assert logs[-1].startswith("Couldn't join the blocks (") and logs[-1].endswith("The blocks are kept.")
    assert c.exists() and d.exists() and not (out / "Bad [y].mp4").exists()
    assert list(tmpdir.iterdir()) == []


@needs_ffmpeg
def test_convert_leftover_recordings_joins_the_blocks(tmp_path):
    ffmpeg, ffprobe = Path(shutil.which("ffmpeg")), Path(shutil.which("ffprobe"))
    source = tmp_path / "source.ts"
    _make_stream(source)
    out = tmp_path / "out"
    out.mkdir()
    subprocess.run(downloader.build_segment_command(ffmpeg, str(source), out / "Show [x]", ".part.ts", 4),
                   check=True, capture_output=True)
    job = Job(Tools(FAKE, ffmpeg, ffprobe), Settings(output_dir=str(out), live_join=True),
              log=lambda line: None, progress=lambda *a: None)
    files = job.convert_leftovers()
    assert [f.name for f in files] == [f"Show [x] 00{n}.mp4" for n in (1, 2, 3)] + ["Show [x].mp4"]
    _check_blocks_line_up(files[:3], source)
    _check_joined(files[3], source)


def test_join_box_goes_with_blocks(tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")
    monkeypatch.setenv("CLIPCLAW_CONFIG_DIR", str(tmp_path))
    from clipclaw import gui, settings as settings_mod

    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("no display")
    try:
        app = gui.App(root)
        assert app.live_join_cb.instate(["disabled"])
        app.live_split_var.set(True)
        app.live_join_var.set(True)
        app._on_option_change()
        assert app.live_join_cb.instate(["!disabled"])
        assert settings_mod.load().live_join is True
        assert app.live_join_cb in app.live_opts
    finally:
        root.destroy()
