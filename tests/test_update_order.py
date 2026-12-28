"""At start (and from Check for updates) ClipClaw checks for a new version
of itself first. The tool check waits until that check is done, and if a
new ClipClaw is out, until the user has chosen Update or Stay."""

import time

import pytest

DONT_WAIT = 1 << 1  # as in _tkinter, which isn't there without tkinter


@pytest.fixture
def start(tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")
    monkeypatch.setenv("CLIPCLAW_CONFIG_DIR", str(tmp_path))
    from clipclaw import gui, selfupdate, tools

    calls = []
    made = []

    def make(app_status):
        def status():
            calls.append("clipclaw")
            return app_status

        def update_all(log=print, progress=None, extras_enabled=True):
            calls.append("tools")
            return tools.UpdateResult()

        monkeypatch.setattr(selfupdate, "status", status)
        monkeypatch.setattr(tools, "update_all", update_all)
        monkeypatch.setattr(gui, "find_tools", lambda: None)
        try:
            root = tk.Tk()
        except tk.TclError:
            pytest.skip("no display")
        made.append(root)
        return root, gui.App(root), calls

    yield make
    for root in made:
        try:
            root.destroy()
        except tk.TclError:
            pass


def pump(root, until, seconds=5.0):
    """Handle the window's events until until() is true, or time is up.

    One event at a time: root.update() only returns once no events are
    left, and with the offer open on the macOS Intel runner that took
    minutes, or never came."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if not root.tk.dooneevent(DONT_WAIT):
            time.sleep(0.02)
        if until():
            return True
    return False


def offer(root):
    import tkinter as tk

    wins = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
    return wins[-1] if wins else None


def test_tools_wait_for_clipclaw_check(start):
    root, app, calls = start(("current", "0.0.1", "https://x/c.whl"))
    assert pump(root, lambda: "tools" in calls)
    assert calls == ["clipclaw", "tools"]
    assert pump(root, lambda: not app.busy)


def test_tools_wait_until_the_offer_is_answered(start):
    root, app, calls = start(("newer", "999.0", "https://x/c.whl"))
    assert pump(root, lambda: offer(root) is not None)
    # The offer is open: the tools haven't started, and nothing can be pressed.
    pump(root, lambda: False, seconds=0.5)
    assert calls == ["clipclaw"]
    assert app.busy
    assert str(app.update_btn.cget("state")) == "disabled"
    assert app.tool_labels["yt-dlp"].cget("text") == "Waiting..."

    stay = [b for b in offer(root).winfo_children()[0].winfo_children()[-1].winfo_children()
            if b.cget("text").startswith("Stay on")][0]
    stay.invoke()
    assert pump(root, lambda: "tools" in calls)
    assert calls == ["clipclaw", "tools"]
    assert pump(root, lambda: not app.busy)


def test_closing_the_offer_counts_as_stay(start):
    root, app, calls = start(("newer", "999.0", "https://x/c.whl"))
    assert pump(root, lambda: offer(root) is not None)
    # What the window's close button runs.
    dlg = offer(root)
    dlg.tk.call(dlg.protocol("WM_DELETE_WINDOW"))
    assert pump(root, lambda: "tools" in calls)
    assert calls == ["clipclaw", "tools"]


def test_failed_clipclaw_update_still_checks_tools(start, monkeypatch):
    from clipclaw import gui, selfupdate

    monkeypatch.setattr(selfupdate, "update_method", lambda: "pip")

    def broken(wheel, log=print):
        raise RuntimeError("no connection")

    monkeypatch.setattr(selfupdate, "pip_upgrade", broken)
    monkeypatch.setattr(gui.messagebox, "showerror", lambda *a, **k: None)
    root, app, calls = start(("newer", "999.0", "https://x/c.whl"))
    assert pump(root, lambda: offer(root) is not None)
    update = [b for b in offer(root).winfo_children()[0].winfo_children()[-1].winfo_children()
              if b.cget("text") == "Update"][0]
    update.invoke()
    assert pump(root, lambda: "tools" in calls)
    assert calls == ["clipclaw", "tools"]


def test_check_for_updates_button_runs_the_same_order(start):
    root, app, calls = start(("current", "0.0.1", "https://x/c.whl"))
    assert pump(root, lambda: "tools" in calls and not app.busy)
    calls.clear()
    app.update_btn.invoke()
    assert pump(root, lambda: "tools" in calls and not app.busy)
    assert calls == ["clipclaw", "tools"]
