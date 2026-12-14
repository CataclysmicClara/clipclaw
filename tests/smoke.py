"""Real-world check run in CI on Windows, macOS and Linux.

1. Installs yt-dlp, ffmpeg, ffprobe and deno into a temp folder.
2. Runs the updater again and expects everything to be up to date.
3. Makes a vertical test clip with the downloaded ffmpeg and converts it to
   1080p50 in both vertical modes.

Not collected by pytest because it needs the network. Run it with
`python tests/smoke.py`.
"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

work = Path(tempfile.mkdtemp(prefix="clipclaw-smoke-"))
os.environ["CLIPCLAW_DATA_DIR"] = str(work / "data")

from clipclaw import tools  # noqa: E402
from clipclaw.downloader import X264, build_ffmpeg_command, pick_encoder, probe  # noqa: E402

first = tools.update_all()
for name, st in first.tools.items():
    print(f"{name:8} {st.state:8} {st.version}")
assert first.ready, "tools missing after first update"
assert first.tools["deno"].path, "deno missing"

second = tools.update_all()
states = {n: s.state for n, s in second.tools.items()}
print("second run:", states)
assert all(s == "ok" for s in states.values()), states

ffmpeg = first.tools["ffmpeg"].path
ffprobe = first.tools["ffprobe"].path
src = work / "vertical.mp4"
subprocess.run(
    [str(ffmpeg), "-loglevel", "error", "-y",
     "-f", "lavfi", "-i", "testsrc2=size=720x1280:rate=30",
     "-f", "lavfi", "-i", "sine=frequency=440",
     "-t", "2", "-c:v", "libx264", "-c:a", "aac", "-shortest", str(src)],
    check=True,
)
info = probe(ffprobe, src)
assert info.vertical and info.has_audio

# Whatever pick_encoder finds here (usually x264: CI machines have no
# graphics card encoder) has to make a valid file too.
encoder = pick_encoder(ffmpeg, True, print)
runs = [("rotate", X264), ("pillarbox", X264)]
if encoder.gpu:
    runs.append(("rotate", encoder))
for mode, enc in runs:
    dst = work / f"out-{mode}-{enc.name}.mp4"
    subprocess.run(build_ffmpeg_command(ffmpeg, src, dst, info, mode, enc), check=True,
                   stdout=subprocess.DEVNULL)
    out = json.loads(subprocess.run(
        [str(ffprobe), "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height,r_frame_rate", "-of", "json", str(dst)],
        capture_output=True, text=True, check=True).stdout)["streams"][0]
    print(mode, enc.name, out)
    assert (out["width"], out["height"], out["r_frame_rate"]) == (1920, 1080, "50/1"), out

ytdlp = first.tools["yt-dlp"].path
print(subprocess.run([str(ytdlp), "--version"], capture_output=True, text=True).stdout.strip())
print("smoke test passed on", sys.platform)
