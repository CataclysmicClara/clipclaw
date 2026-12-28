"""Folding a section out or back in (Advanced options, Live stream, the
tools list) only makes the window taller or shorter. Nothing moves
sideways, nothing above the section moves at all, and the window never
gets wider. Checked at two text sizes, since Windows and macOS often run
at 1.333 or 2.0."""

import pytest

SCALINGS = (1.333, 2.0)


@pytest.fixture
def window(tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")
    monkeypatch.setenv("CLIPCLAW_CONFIG_DIR", str(tmp_path))
    from clipclaw import gui

    made = []

    def make(scaling):
        try:
            root = tk.Tk()
        except tk.TclError:
            pytest.skip("no display")
        made.append(root)
        root.tk.call("tk", "scaling", scaling)
        return root, gui.App(root)

    yield make
    for root in made:
        root.destroy()


def _watched(app):
    """Every widget that must stay put sideways, and the ones above the
    Options box's fold-out sections, which mustn't move at all."""
    upper = [app.convert_cb, app.rotate_rb, app.pillar_rb, app.gpu_cb, app.best_rb, app.mp4_rb,
             app.mp3_rb, app.m4a_rb, app.adv_btn]
    right = [app.update_btn, app.guide_btn]
    lower = [app.download_btn, app.progress]
    return upper, right, lower


def _layout(root, app, below=()):
    """The window width, where every watched widget sits sideways, and
    how high up the ones above the fold sit (leaving out below)."""
    root.update()
    upper, right, lower = _watched(app)
    xs = [w.winfo_rootx() for w in upper + right + lower]
    ys = [w.winfo_rooty() for w in upper + right if w not in below]
    return root.winfo_width(), xs, ys


def _check_fold(root, app, fold, below=()):
    width, xs, ys = _layout(root, app, below)
    height = app.main.winfo_reqheight()
    asked = root.winfo_reqwidth()
    fold(True)
    # The window itself may not be resized yet on a CI desktop, so check
    # what it asks for. Compare with what it asked for before rather than
    # its width: on a small CI screen the window can be narrower than it
    # asks to be.
    assert app.main.winfo_reqheight() > height
    assert root.winfo_reqwidth() <= asked
    assert _layout(root, app, below) == (width, xs, ys)
    fold(False)
    assert _layout(root, app, below) == (width, xs, ys)


@pytest.mark.parametrize("scaling", SCALINGS)
def test_advanced_options_only_make_the_window_taller(window, scaling):
    root, app = window(scaling)
    app._show_advanced(False)
    _check_fold(root, app, app._show_advanced)


@pytest.mark.parametrize("scaling", SCALINGS)
def test_advanced_options_line_up_with_the_options_above(window, scaling):
    """The second columns start in the same place. The third column above
    stays as close as its own widgets allow: the wider advanced drop-downs
    don't push it out."""
    root, app = window(scaling)
    app._show_advanced(True)
    root.update()
    assert app.audio_lang_box.winfo_rootx() == app.rotate_rb.winfo_rootx() == app.best_rb.winfo_rootx()
    widest = max(w.winfo_reqwidth() for w in (app.rotate_rb, app.best_rb, app.mp3_rb))
    assert app.pillar_rb.winfo_rootx() - app.rotate_rb.winfo_rootx() == widest + 10
    assert app.pillar_rb.winfo_rootx() < app.lookup_btn.winfo_rootx()


@pytest.mark.parametrize("scaling", SCALINGS)
def test_live_stream_with_advanced_open_or_closed(window, scaling):
    root, app = window(scaling)

    def live(on):
        app.live_var.set(on)
        app._toggle_live()

    for shown in (False, True):
        app._show_advanced(shown)
        # The Advanced options button sits below the live stream rows.
        _check_fold(root, app, live, below=[app.adv_btn])


@pytest.mark.parametrize("scaling", SCALINGS)
def test_long_summary_wraps_instead_of_widening(window, scaling):
    root, app = window(scaling)
    app._show_advanced(False)
    width, xs, _ = _layout(root, app)
    asked = root.winfo_reqwidth()
    app.audio_choices = {"Japanese": "ja"}
    app.audio_lang_var.set("Japanese")
    for var in (app.burn_var, app.playlists_var, app.cookies_on_var, app.section_var):
        var.set(True)
    app._apply_option_states()
    assert app.adv_summary.cget("text").count(",") == 4
    assert _layout(root, app)[:2] == (width, xs)
    assert root.winfo_reqwidth() <= asked


@pytest.mark.parametrize("scaling", SCALINGS)
def test_tools_list_moves_nothing_sideways(window, scaling):
    root, app = window(scaling)
    app._show_tools_box(False)
    width, xs, _ = _layout(root, app)
    asked = root.winfo_reqwidth()
    app._show_tools_box(True)
    assert root.winfo_reqwidth() <= asked
    assert _layout(root, app)[:2] == (width, xs)


@pytest.mark.parametrize("scaling", SCALINGS)
def test_every_live_stream_row_fits_the_width_already_there(window, scaling):
    """Each row of the Live stream section, the join box included, fits
    inside the Options box as it is with the section closed."""
    root, app = window(scaling)
    app._show_advanced(False)
    root.update()
    width = app.opt_box.winfo_width()
    app.live_var.set(True)
    app._toggle_live()
    root.update()
    assert app.opt_box.winfo_width() == width
    left = app.opt_box.winfo_rootx()
    for w in app.live_opts:
        assert w.winfo_rootx() - left + w.winfo_width() <= width, w


@pytest.mark.parametrize("scaling", SCALINGS)
def test_tool_names_beside_the_links_move_nothing(window, scaling, monkeypatch):
    """The tool each link goes to shows beside it, in room the links box
    gave up, so pasting links never widens the window or moves anything."""
    from clipclaw import extras, gui

    # The start-up tool check can finish during root.update() below and
    # read the installed tools again, so make that read agree.
    monkeypatch.setattr(extras, "available", lambda: dict.fromkeys(("gallery-dl", "you-get", "Instaloader")))
    monkeypatch.setattr(gui, "find_tools", lambda: None)
    root, app = window(scaling)
    app.extras_installed = {"gallery-dl", "you-get", "Instaloader"}
    width, xs, ys = _layout(root, app)
    asked = root.winfo_reqwidth()
    paste = app.url_text.master.grid_slaves(row=0, column=2)[0]
    paste_x = paste.winfo_rootx()
    links = [
        "https://www.instagram.com/p/C1a2b3c4d5e/",
        "https://www.pixiv.net/en/artworks/112233445",
        "https://x.com/someone/status/1860000000000000000" + "0" * 80,
        "https://www.youtube.com/watch?v=abc",
    ]
    app.url_text.insert("1.0", "\n".join(links))
    root.update()
    assert app.route_text.get("1.0", "end-1c").split("\n") == [
        "Instaloader/yt-dlp", "gallery-dl", "yt-dlp/gallery-dl", "yt-dlp",
    ]
    assert root.winfo_reqwidth() <= asked
    assert _layout(root, app) == (width, xs, ys)
    assert paste.winfo_rootx() == paste_x
    # The longest name fits in the room it has.
    font = app.route_text.cget("font")
    need = root.tk.call("font", "measure", font, "Instaloader/yt-dlp")
    assert app.route_text.winfo_width() >= int(need)
    # Turned off, every link goes to yt-dlp.
    app.other_var.set(False)
    app._apply_option_states()
    assert set(app.route_text.get("1.0", "end-1c").split("\n")) == {"yt-dlp"}


@pytest.mark.parametrize("scaling", SCALINGS)
@pytest.mark.parametrize("wider", (False, True))
def test_a_long_tool_message_wraps_instead_of_widening(window, scaling, wider):
    """wider: the window is wider than it asks to be, as when its minimum
    size is more than its contents need (Windows CI at 1.333)."""
    from clipclaw import tools

    root, app = window(scaling)
    if wider:
        root.update()
        root.minsize(root.winfo_reqwidth() + 200, 300)
    app._show_tools_box(True)
    root.update()
    width, xs, _ = _layout(root, app)
    asked = root.winfo_reqwidth()
    result = tools.UpdateResult()
    for name in tools.SHOWN_TOOLS:
        result.tools[name] = tools.ToolStatus(name, None, "", "error", "ERROR: Could not find a version " * 8)
    app._show_tool_labels(result)
    root.update()
    assert root.winfo_reqwidth() <= asked
    assert _layout(root, app)[:2] == (width, xs)


@pytest.mark.parametrize("scaling", SCALINGS)
def test_pixiv_sign_in_note_moves_nothing(window, scaling, monkeypatch, tmp_path):
    """Signing in to Pixiv changes the note beside Sign in to Pixiv. A long
    account name wraps it to the width already there."""
    from clipclaw import pixiv

    monkeypatch.setenv("CLIPCLAW_CONFIG_DIR", str(tmp_path))
    root, app = window(scaling)
    for shown in (False, True):
        app._show_advanced(shown)
        width, xs, ys = _layout(root, app)
        asked = root.winfo_reqwidth()
        pixiv.save("token", "A very long Pixiv account name " * 4)
        app._show_pixiv_state()
        assert app.pixiv_note.cget("text").startswith("Signed in as A very long")
        assert root.winfo_reqwidth() <= asked
        assert _layout(root, app)[:2] == (width, xs)
        pixiv.sign_out()
        app._show_pixiv_state()
        assert _layout(root, app)[:2] == (width, xs)
    # The Pixiv row fits inside the Options box.
    root.update()
    right = app.opt_box.winfo_rootx() + app.opt_box.winfo_width()
    for w in (app.pixiv_btn, app.pixiv_note):
        assert w.winfo_rootx() + w.winfo_width() <= right


@pytest.mark.parametrize("fold", ("advanced", "live", "tools"))
def test_window_holds_still_while_a_section_folds(window, fold, monkeypatch):
    """On Windows the window stops repainting before a section folds out
    or away. The new size and the layout at that size are done before it
    repaints, once, and all before the click returns, so nothing is left
    for the main loop to draw half-finished."""
    from clipclaw import gui

    root, app = window(1.333)
    root.update()
    calls = []
    monkeypatch.setattr(gui, "set_redraw", lambda hwnd, on: calls.append(("redraw", on)))
    monkeypatch.setattr(gui, "repaint", lambda hwnd: calls.append(("repaint",)))
    app.win_redraw = True
    toggles = {
        "advanced": lambda on: app._show_advanced(on),
        "live": lambda on: (app.live_var.set(on), app._toggle_live()),
        "tools": lambda on: app._show_tools_box(on),
    }
    toggle = toggles[fold]
    toggle(False)
    root.update()
    calls.clear()

    seen = []
    real_geometry = root.geometry
    monkeypatch.setattr(root, "geometry", lambda *a: (seen.append(list(calls)), real_geometry(*a))[1])
    shown = []
    real_thaw = app._thaw_redraw

    def thaw():
        # What the window looks like the moment it repaints.
        shown.append((root.winfo_height(), app.download_btn.winfo_y(), app.main.winfo_height()))
        real_thaw()

    monkeypatch.setattr(app, "_thaw_redraw", thaw)
    toggle(True)
    # Frozen before anything moved, still frozen when the window grew,
    # and repainted once, before the click returned.
    assert seen == [[("redraw", False)]]
    assert calls == [("redraw", False), ("redraw", True), ("repaint",)]
    # Nothing moves after the repaint: the main loop has nothing left to do.
    root.update()
    assert shown == [(root.winfo_height(), app.download_btn.winfo_y(), app.main.winfo_height())]
    calls.clear()
    toggle(False)
    assert calls == [("redraw", False), ("redraw", True), ("repaint",)]


def test_no_freeze_off_windows(window, monkeypatch):
    from clipclaw import gui

    root, app = window(1.333)
    monkeypatch.setattr(gui, "set_redraw", lambda hwnd, on: pytest.fail("froze off Windows"))
    app.win_redraw = False
    app._show_advanced(not app.adv_shown)


@pytest.mark.skipif(not __import__("sys").platform.startswith("win"), reason="Windows only")
def test_real_freeze_on_windows(window, monkeypatch):
    """The real WM_SETREDRAW calls: the window counts as hidden to Windows
    while frozen, and is back as soon as the section has folded out."""
    import ctypes

    root, app = window(1.333)
    root.update()
    visible = ctypes.windll.user32.IsWindowVisible
    hwnd = root.winfo_id()
    assert visible(hwnd)
    states = []
    real_settle = app._settle
    monkeypatch.setattr(app, "_settle", lambda: (states.append(visible(hwnd)), real_settle())[1])
    app._show_advanced(not app.adv_shown)
    assert states == [0]
    assert visible(hwnd)


@pytest.mark.parametrize("scaling", SCALINGS)
def test_download_button_picture_is_one_piece(window, scaling):
    """The middle of the Download button's picture is bigger than the
    button, so Tk draws it as one tile. A tiny middle meant thousands of
    tiles, and on Windows the button took about 0.2 seconds to redraw
    every time the window changed size."""
    from clipclaw import gui

    root, app = window(scaling)
    root.update()
    assert app.download_btn.winfo_width() < gui.ROUNDED_MIDDLE[0]
    assert app.download_btn.winfo_height() < gui.ROUNDED_MIDDLE[1]
    # The bigger picture doesn't make the button bigger.
    assert app.download_btn.winfo_reqwidth() < 400
