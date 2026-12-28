"""Temporary: time each step of a section folding out, on Windows."""
import sys, time, functools
sys.path.insert(0, sys.argv[1])
import ctypes
ctypes.windll.shcore.SetProcessDpiAwareness(1)
import tkinter as tk
import _tkinter
from clipclaw import __version__, gui, selfupdate, tools
selfupdate.fetch_latest = lambda: (__version__, "")
tools.update_all = lambda log=print, progress=None, **kw: tools.UpdateResult()
root = tk.Tk()
app = gui.App(root)
root.geometry("+0+0")
for _ in range(60):
    root.update(); time.sleep(0.02)
app._show_tools_box(False); app._show_advanced(False)
for _ in range(20):
    root.update(); time.sleep(0.02)

log = []
def wrap(obj, name):
    real = getattr(obj, name)
    @functools.wraps(real)
    def f(*a, **k):
        t = time.perf_counter()
        try:
            return real(*a, **k)
        finally:
            log.append((name, (time.perf_counter() - t) * 1000))
    setattr(obj, name, f)
for n in ("_fit_options", "_wrap_tool_labels", "_settle", "_thaw_redraw", "_window_events", "_apply_option_states", "_update_tools_flags", "_redraw_log", "_show_routes"):
    if hasattr(app, n):
        wrap(app, n)
real_call = root.tk.call
def counted_dooneevent(flags=0, _d=root.tk.dooneevent):
    t = time.perf_counter(); r = _d(flags); log.append(("dooneevent->%d" % r, (time.perf_counter() - t) * 1000)); return r
try:
    root.tk.dooneevent = counted_dooneevent
except Exception as e:
    print("can't wrap dooneevent", e)

def step(label, f):
    for _ in range(5):
        root.update(); time.sleep(0.01)
    log.clear()
    a = time.perf_counter(); f(); b = time.perf_counter()
    root.update_idletasks(); c = time.perf_counter()
    root.update(); d = time.perf_counter()
    for _ in range(20):
        root.update(); time.sleep(0.01)
    summary = {}
    for n, ms in log:
        cnt, tot = summary.get(n, (0, 0)); summary[n] = (cnt + 1, tot + ms)
    print(f"TIMING {label}: call {1000*(b-a):.0f}ms idle {1000*(c-b):.0f}ms update {1000*(d-c):.0f}ms | "
          + ", ".join(f"{n} x{cnt} {tot:.0f}ms" for n, (cnt, tot) in summary.items()))

w, h = root.winfo_width(), root.winfo_height()
print("TIMING download button", app.download_btn.winfo_width(), "x", app.download_btn.winfo_height())
step("redraw download button", lambda: app.download_btn.configure(text="Download "))
step("redraw download button back", lambda: app.download_btn.configure(text="Download"))
step("grow 50 by hand", lambda: root.geometry(f"{w}x{h+50}"))
step("shrink back", lambda: root.geometry(f"{w}x{h}"))
for nf in (False, True):
    app.win_redraw = not nf and sys.platform.startswith("win")
    tag = " nofreeze" if nf else ""
    step("tools open" + tag, lambda: app._show_tools_box(True))
    step("tools close" + tag, lambda: app._show_tools_box(False))
    step("advanced open" + tag, lambda: app._show_advanced(True))
    step("advanced close" + tag, lambda: app._show_advanced(False))
    step("live on" + tag, lambda: (app.live_var.set(True), app._toggle_live()))
    step("live off" + tag, lambda: (app.live_var.set(False), app._toggle_live()))
    step("tools_box.grid alone" + tag, lambda: app.tools_box.grid())
    step("tools_box.grid_remove alone" + tag, lambda: app.tools_box.grid_remove())
root.destroy()
