"""Temporary: film ClipClaw's window while sections fold out and away,
and count the frames that are neither the old picture nor the new one.
The filming runs in a separate process, so it can't slow ClipClaw down.

    python flicker_probe.py <src folder> <label> [nofreeze]
"""
import base64
import io
import os
import pickle
import subprocess
import sys
import tempfile
import time

if sys.argv[1] == "--film":
    # Child: film BOX for SECONDS, starting at once, then pickle the frames.
    from PIL import ImageGrab
    import ctypes
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
    box = tuple(int(v) for v in sys.argv[2].split(","))
    seconds, out = float(sys.argv[3]), sys.argv[4]
    frames = []
    print("ready", flush=True)
    end = time.time() + seconds
    while time.time() < end:
        im = ImageGrab.grab(box)
        frames.append((time.time(), im.convert("L").tobytes(), im.size))
    with open(out, "wb") as fh:
        pickle.dump(frames, fh)
    raise SystemExit(0)

sys.path.insert(0, sys.argv[1])
label = sys.argv[2]
nofreeze = "nofreeze" in sys.argv[3:]

import ctypes
ctypes.windll.shcore.SetProcessDpiAwareness(1)

import tkinter as tk
from PIL import Image, ImageChops, ImageGrab, ImageStat

from clipclaw import __version__, gui, selfupdate, tools

selfupdate.fetch_latest = lambda: (__version__, "")
tools.update_all = lambda log=print, progress=None, **kw: tools.UpdateResult()

root = tk.Tk()
back = tk.Toplevel(root, bg="#808080")
back.overrideredirect(True)
back.geometry(f"{root.winfo_screenwidth()}x{root.winfo_screenheight()}+0+0")
back.update()
app = gui.App(root)
if nofreeze:
    app.win_redraw = False
root.geometry("+0+0")
root.lift()
root.attributes("-topmost", True)
for _ in range(60):
    root.update()
    time.sleep(0.03)

sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
BOX = (0, 0, min(sw, root.winfo_width() + 40), min(sh, 1000))
print(f"PROBE {label} screen {sw}x{sh}, window {root.winfo_width()}x{root.winfo_height()}")


def grab():
    return ImageGrab.grab(BOX).convert("L")


def diff(a, b):
    return ImageStat.Stat(ImageChops.difference(a, b)).mean[0]


def pump(seconds):
    end = time.time() + seconds
    while time.time() < end:
        root.update()
        time.sleep(0.004)


def film(toggle):
    pump(0.4)
    before = grab()
    out = tempfile.mktemp(suffix=".pkl")
    p = subprocess.Popen([sys.executable, __file__, "--film", ",".join(map(str, BOX)), "1.0", out],
                         stdout=subprocess.PIPE, text=True)
    p.stdout.readline()
    pump(0.2)
    t0 = time.time()
    toggle()
    took = time.time() - t0
    pump(1.0)
    p.wait()
    pump(0.3)
    after = grab()
    with open(out, "rb") as fh:
        frames = pickle.load(fh)
    os.remove(out)
    odd = []
    for ts, data, size in frames:
        f = Image.frombytes("L", size, data)
        d = min(diff(f, before), diff(f, after))
        if d > 0.3:
            odd.append((ts - t0, d, f))
    return len(frames), odd, took


toggles = [
    ("tools open", lambda: app._show_tools_box(True)),
    ("tools close", lambda: app._show_tools_box(False)),
    ("advanced open", lambda: app._show_advanced(True)),
    ("advanced close", lambda: app._show_advanced(False)),
    ("live on", lambda: (app.live_var.set(True), app._toggle_live())),
    ("live off", lambda: (app.live_var.set(False), app._toggle_live())),
]
app._show_tools_box(False)
app._show_advanced(False)
pump(0.5)
worst = []
total = 0
for rnd in range(2):
    for name, toggle in toggles:
        n, odd, took = film(toggle)
        total += len(odd)
        span = (odd[-1][0] - odd[0][0]) * 1000 if odd else 0
        print(f"PROBE {label} {name}: click took {took*1000:.0f}ms, {n} frames, {len(odd)} in between "
              f"over {span:.0f}ms: " + ", ".join(f"{t*1000:.0f}ms/{d:.1f}" for t, d, _ in odd))
        worst.extend((name, t, d, f) for t, d, f in odd)
print(f"PROBE {label} TOTAL in-between frames: {total}")
if worst:
    worst.sort(key=lambda x: x[1])
    pick = worst[:: max(1, len(worst) // 8)][:8]
    w, h = pick[0][3].size
    s = 0.3
    W, H = int(w * s), int(h * s)
    sheet = Image.new("L", (W * 4, H * ((len(pick) + 3) // 4)), 255)
    for k, (_, _, _, f) in enumerate(pick):
        sheet.paste(f.resize((W, H)), ((k % 4) * W, (k // 4) * H))
    buf = io.BytesIO()
    sheet.save(buf, "JPEG", quality=60)
    data = base64.b64encode(buf.getvalue()).decode()
    print(f"SHEET {label} " + " | ".join(f"{n}@{t*1000:.0f}ms" for n, t, _, _ in pick))
    for i in range(0, len(data), 4000):
        print(f"B64 {label} {data[i:i+4000]}")
root.destroy()
