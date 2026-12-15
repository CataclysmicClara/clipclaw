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
from clipclaw.downloader import (  # noqa: E402
    X264,
    build_burn_command,
    build_ffmpeg_command,
    pick_encoder,
    probe,
)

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

# Burned-in subtitles: the downloaded ffmpeg has to find a font on every
# system. ffmpeg runs in the folder with the subtitle file, as in the app.
# Each is made twice, with a line on screen and with the line after the
# end, and a frame from each is compared.
(work / "subs-0.srt").write_text("1\n00:00:00,000 --> 00:00:02,000\nHello there\n", encoding="utf-8")
(work / "subs-1.srt").write_text("1\n00:01:00,000 --> 00:01:02,000\nToo late\n", encoding="utf-8")
for kind in ("burn", "convert"):
    frames = []
    for subs in ("subs-0.srt", "subs-1.srt"):
        dst = work / f"{kind}-{subs}.mp4"
        if kind == "burn":
            cmd = build_burn_command(ffmpeg, src, dst, subs)
        else:
            cmd = build_ffmpeg_command(ffmpeg, src, dst, info, "rotate", X264, subs=subs)
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, cwd=work)
        frame = work / f"{kind}-{subs}.png"
        subprocess.run([str(ffmpeg), "-loglevel", "error", "-y", "-ss", "1", "-i", str(dst),
                        "-frames:v", "1", str(frame)], check=True)
        frames.append(frame.read_bytes())
    assert frames[0] != frames[1], f"no subtitles drawn ({kind})"
    print("burned in subtitles:", kind)

ytdlp = first.tools["yt-dlp"].path
print(subprocess.run([str(ytdlp), "--version"], capture_output=True, text=True).stdout.strip())
print("smoke test passed on", sys.platform)
