import os
import sys
import threading
import time
from pathlib import Path

import pytest

from clipclaw.downloader import Cancelled, Job, Tools, unique_path
from clipclaw.settings import Settings

# A stand-in for yt-dlp: starts a grandchild (like yt-dlp starting ffmpeg),
# prints its PID, then prints lines without end.
CHATTY = r"""
import subprocess, sys, time
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
print("CHILD", child.pid, flush=True)
i = 0
while True:
    print("[download] line", i, "padding padding padding padding", flush=True)
    i += 1
"""


def _job(tmp_path):
    fake = Path(sys.executable)
    return Job(
        Tools(fake, fake, fake),
        Settings(output_dir=str(tmp_path), convert_1080p50=False),
        log=lambda m: None,
        progress=lambda *a: None,
    )


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    # A killed child of a dead parent may linger as a zombie for a moment.
    try:
        with open(f"/proc/{pid}/stat") as f:
            return f.read().split()[2] != "Z"
    except OSError:
        return True


def test_cancel_before_start_raises_without_running(tmp_path):
    job = _job(tmp_path)
    job.cancel()
    with pytest.raises(Cancelled):
        job.run("https://example.com/v")
    with pytest.raises(Cancelled):
        job._popen([sys.executable, "-c", "print(1)"])


def test_cancel_while_output_is_unread_does_not_hang(tmp_path):
    """The old code broke out of the read loop and waited on a process
    whose pipe nobody read any more, which never finished."""
    job = _job(tmp_path)
    proc = job._popen([sys.executable, "-c", CHATTY])
    child_pid = int(proc.stdout.readline().split()[1])
    job._cancel.set()  # flag only, as if Cancel came between two checks
    finished = threading.Event()

    def finish():
        job._finish(proc)
        finished.set()

    threading.Thread(target=finish, daemon=True).start()
    assert finished.wait(20), "waiting on a cancelled process hung"
    if os.name != "nt":
        deadline = time.time() + 10
        while _alive(child_pid) and time.time() < deadline:
            time.sleep(0.1)
        assert not _alive(child_pid), "the grandchild (ffmpeg's role) survived"


def test_cancel_from_another_thread_stops_the_process_tree(tmp_path):
    job = _job(tmp_path)
    proc = job._popen([sys.executable, "-c", CHATTY])
    child_pid = int(proc.stdout.readline().split()[1])
    threading.Timer(0.5, job.cancel).start()
    start = time.time()
    for _ in proc.stdout:
        if job.cancelled:
            break
    job._finish(proc)
    assert time.time() - start < 20
    assert proc.returncode is not None
    if os.name != "nt":
        deadline = time.time() + 10
        while _alive(child_pid) and time.time() < deadline:
            time.sleep(0.1)
        assert not _alive(child_pid)


def test_unique_path(tmp_path):
    first = tmp_path / "clip [1080p50].mp4"
    assert unique_path(first) == first
    first.write_bytes(b"x")
    assert unique_path(first).name == "clip [1080p50] (2).mp4"
    (tmp_path / "clip [1080p50] (2).mp4").write_bytes(b"x")
    assert unique_path(first).name == "clip [1080p50] (3).mp4"


FAKE_YTDLP = r'''#!{python}
import subprocess, sys
args = sys.argv[1:]
out_dir = args[args.index("-P") + 1]
paths_file = args[args.index("--print-to-file") + 2]
dst = out_dir + "/Test clip [abc123].mp4"
subprocess.run(["{ffmpeg}", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=25",
                "-t", "1", "-pix_fmt", "yuv420p", dst], check=True)
open(paths_file, "w").write(dst + "\n")
'''


@pytest.mark.skipif(os.name == "nt", reason="the fake yt-dlp is a script with a shebang")
def test_convert_lands_whole_and_never_overwrites(tmp_path):
    import shutil

    ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not (ffmpeg and ffprobe):
        pytest.skip("needs ffmpeg and ffprobe on PATH")
    fake = tmp_path / "yt-dlp"
    fake.write_text(FAKE_YTDLP.format(python=sys.executable, ffmpeg=ffmpeg))
    fake.chmod(0o755)
    out = tmp_path / "out"
    job = Job(
        Tools(fake, Path(ffmpeg), Path(ffprobe)),
        Settings(output_dir=str(out), convert_1080p50=True),
        log=lambda m: None,
        progress=lambda *a: None,
    )
    first = job.run("https://example.com/v")
    second = job.run("https://example.com/v")
    assert [p.name for p in first] == ["Test clip [abc123] [1080p50].mp4"]
    assert [p.name for p in second] == ["Test clip [abc123] [1080p50] (2).mp4"]
    # Only the two finished files: no temp folders, no half-written MP4s.
    assert {p.name for p in out.iterdir()} == {first[0].name, second[0].name}
