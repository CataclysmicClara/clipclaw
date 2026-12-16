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
