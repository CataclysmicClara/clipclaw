"""Temporary: film ClipClaw's window while sections fold out and away,
and count the frames that are neither the old picture nor the new one.

    python flicker_probe.py <src folder> <label>
"""
import base64
import io
import sys
import threading
import time

sys.path.insert(0, sys.argv[1])
label = sys.argv[2]

import ctypes
ctypes.windll.shcore.SetProcessDpiAwareness(1)

import tkinter as tk
from PIL import Image, ImageChops, ImageGrab, ImageStat

from clipclaw import __version__, gui, selfupdate, tools

selfupdate.fetch_latest = lambda: (__version__, "")
tools.update_all = lambda log=print, progress=None, **kw: tools.UpdateResult()

root = tk.Tk()
# A plain backdrop, so only ClipClaw changes on screen.
back = tk.Toplevel(root, bg="#808080")
back.overrideredirect(True)
back.geometry(f"{root.winfo_screenwidth()}x{root.winfo_screenheight()}+0+0")
back.update()
app = gui.App(root)
root.geometry("+0+0")
for _ in range(30):
    root.update()
    time.sleep(0.03)
root.lift()
root.attributes("-topmost", True)
for _ in range(30):
    root.update()
    time.sleep(0.03)

sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
print(f"PROBE {label} screen {sw}x{sh}, window {root.winfo_width()}x{root.winfo_height()}")
BOX = (0, 0, min(sw, root.winfo_width() + 40), sh)


def grab():
    return ImageGrab.grab(BOX).convert("L")


def diff(a, b):
    return ImageStat.Stat(ImageChops.difference(a, b)).mean[0]


def film(toggle):
    for _ in range(20):
        root.update()
        time.sleep(0.02)
    before = grab()
    frames = []
    stop = threading.Event()

    def run():
        while not stop.is_set():
            frames.append((time.perf_counter(), grab()))

    t = threading.Thread(target=run)
    t.start()
    time.sleep(0.15)
    t0 = time.perf_counter()
    toggle()
    end = time.perf_counter() + 0.8
    while time.perf_counter() < end:
        root.update()
        time.sleep(0.005)
    stop.set()
    t.join()
    for _ in range(10):
        root.update()
        time.sleep(0.02)
    after = grab()
    print(f"PROBE {label} window now {root.winfo_width()}x{root.winfo_height()}")
    odd = []
    for ts, f in frames:
        d = min(diff(f, before), diff(f, after))
        if d > 0.3:
            odd.append((ts - t0, d, f))
    return len(frames), odd, diff(before, after), (time.perf_counter() - t0)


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
worst = []
total_odd = 0
for rnd in range(3):
    for name, toggle in toggles:
        n, odd, change, _ = film(toggle)
        total_odd += len(odd)
        print(f"PROBE {label} round {rnd} {name}: {n} frames, {len(odd)} in between, "
              f"change {change:.1f}, odd at " + ", ".join(f"{t*1000:.0f}ms/{d:.1f}" for t, d, _ in odd))
        worst.extend((name, t, d, f) for t, d, f in odd)
print(f"PROBE {label} TOTAL in-between frames: {total_odd}")
worst.sort(key=lambda x: -x[2])
if worst:
    pick = worst[:8]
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
