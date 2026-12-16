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
    """An MPEG-TS stream with a keyframe every second, like a live stream."""
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y",
         "-f", "lavfi", "-i", "testsrc=size=160x90:rate=25",
         "-f", "lavfi", "-i", "sine=sample_rate=48000",
         "-t", str(seconds), "-c:v", "libx264", "-preset", "ultrafast", "-g", "25", "-sc_threshold", "0",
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


def _check_blocks_join(blocks, source):
    """Every packet of source is in exactly one block, in order, and each
    block starts with a keyframe."""
    for stream in ("v", "a"):
        joined = []
        for b in blocks:
            packets = _packets(b, stream)
            assert packets, (b, stream)
            if stream == "v":
                assert "K" in packets[0][2], f"{b.name} doesn't start on a keyframe"
            if joined:
                last_pts, last_duration = int(joined[-1][0]), int(joined[-1][1])
                assert int(packets[0][0]) == last_pts + last_duration, f"gap or overlap before {b.name}"
            joined += packets
        assert len(joined) == len(_packets(source, stream))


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
print("out_time_us=12000000", file=sys.stderr, flush=True)
print("total_size=%d" % len(data), file=sys.stderr, flush=True)
print("progress=continue", file=sys.stderr, flush=True)
if mode == "end":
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
    assert [f.name for f in files] == ["Stream 100% [abc] 001.ts", "Stream 100% [abc] 002.ts",
                                       "Stream 100% [abc] 003.ts"]
    assert sorted(p.name for p in out.iterdir()) == [f.name for f in files]
    _check_blocks_join(files, source)
    assert "Saved 3 blocks." in logs
    assert not any("Destination: -" in line for line in logs)
    assert "Recording  0:12  " in progress[-1]


@needs_ffmpeg
def test_stop_recording_keeps_the_blocks(tmp_path, monkeypatch):
    job, source, out, logs, _ = _block_job(tmp_path, monkeypatch, "run")
    t, result = _run_in_thread(job)
    _wait_for(lambda: any(p.name.endswith("003.ts") for p in out.iterdir()))
    time.sleep(0.5)
    job.stop_recording()
    t.join(30)
    files = result.get("files")
    assert files and len(files) == 3, result
    _check_blocks_join(files, source)
    assert logs[-1] == "Stopped recording."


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
    blocks = job._split_recording(rec)
    assert [b.name for b in blocks] == [f"Show [abc] 00{n}.ts" for n in (1, 2, 3)]
    assert not rec.exists()
    _check_blocks_join(blocks, source)
    # ffmpeg can't read it: the recording is kept whole.
    bad = tmp_path / "Bad [xyz].ts"
    bad.write_bytes(b"not a video")
    assert job._split_recording(bad) == [bad]
    assert bad.exists() and not list(tmp_path.glob("Bad [[]xyz[]] 0*"))
    assert logs[-1].startswith("Couldn't cut the recording into blocks")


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
