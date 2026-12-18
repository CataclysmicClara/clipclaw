"""Pixiv: the sign-in ClipClaw does for gallery-dl, how the token reaches
gallery-dl, and what the log says when the sign-in is missing. Nothing
here goes online: Pixiv's token address is a stand-in."""

import base64
import gc
import hashlib
import io
import json
import sys
from pathlib import Path
import urllib.error
import urllib.parse
import webbrowser

import pytest

from clipclaw import paths, pixiv, router
from clipclaw.downloader import Job, Tools, build_other_args
from clipclaw.settings import Settings

from test_other_downloaders import _fake_lib

CODE = "OjPKwi9mObA5Pcv3dJkOxi8OWO9Wc2JLflE5aCbKkGU"


@pytest.fixture(autouse=True)
def own_folders(tmp_path, monkeypatch):
    monkeypatch.setenv("CLIPCLAW_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setenv("CLIPCLAW_DATA_DIR", str(tmp_path / "data"))


# ------------------------------------------------------------------ routing


@pytest.mark.parametrize("url", [
    "https://www.pixiv.net/en/users/17089516",
    "https://www.pixiv.net/en/users/17089516/illustrations",
    "https://www.pixiv.net/en/artworks/153382406",
    "https://pixiv.net/artworks/153382406",
])
def test_pixiv_goes_to_gallery_dl_alone(url):
    steps = router.chain(url, True, {"gallery-dl", "you-get", "Instaloader"})
    assert [s.tool for s in steps] == ["gallery-dl"]
    assert router.gallery_only(url)
    assert not router.gallery_only("https://notpixiv.net/x")


def _job(tmp_path, logs, main, other=True, installed=True):
    lib = tmp_path / "lib"
    _fake_lib(lib, "gallery_dl", "gallery-dl", "1.0", main)
    fake = sys.executable
    s = Settings(output_dir=str(tmp_path / "out"), convert_1080p50=False, other_downloaders=other)
    extras = {"gallery-dl": lib} if installed else {}
    return Job(Tools(Path(fake), Path(fake), Path(fake), None, extras), s, log=logs.append,
               progress=lambda *a: None)


# gallery-dl as it answers without a token. Prints the -c file it was given
# (or "no config") first, so the tests can see what it got.
FAKE_NO_TOKEN = """
import sys
args = sys.argv[1:]
print("config:", args[args.index("-c") + 1] if "-c" in args else "no config", flush=True)
print("[pixiv][error] AuthenticationError: 'refresh-token' required.", flush=True)
print("Run `gallery-dl oauth:pixiv` to get one.", flush=True)
sys.exit(4)
"""


def test_a_missing_sign_in_says_what_to_do_and_skips_yt_dlp(tmp_path, monkeypatch):
    logs = []
    job = _job(tmp_path, logs, FAKE_NO_TOKEN)
    monkeypatch.setattr(job, "_run_ytdlp", lambda *a, **k: pytest.fail("asked yt-dlp"))
    with pytest.raises(RuntimeError) as err:
        job.run("https://www.pixiv.net/en/users/17089516")
    assert str(err.value) == pixiv.SIGN_IN_HELP
    assert "config: no config" in logs
    # The gallery-dl command line advice is for a terminal, not for ClipClaw.
    assert not any("oauth:pixiv" in line for line in logs)
    assert not any("trying yt-dlp" in line for line in logs)


def test_a_rejected_sign_in_says_sign_in_again(tmp_path):
    main = FAKE_NO_TOKEN.replace("'refresh-token' required.", "Invalid refresh token")
    job = _job(tmp_path, [], main)
    with pytest.raises(RuntimeError) as err:
        job.run("https://www.pixiv.net/en/artworks/153382406")
    assert str(err.value) == pixiv.EXPIRED_HELP


@pytest.mark.parametrize("other,installed", [(False, True), (True, False)])
def test_pixiv_without_gallery_dl_says_so(tmp_path, monkeypatch, other, installed):
    job = _job(tmp_path, [], FAKE_NO_TOKEN, other=other, installed=installed)
    monkeypatch.setattr(job, "_run_ytdlp", lambda *a, **k: pytest.fail("asked yt-dlp"))
    with pytest.raises(RuntimeError) as err:
        job.run("https://www.pixiv.net/en/artworks/153382406")
    assert str(err.value) == pixiv.NEEDS_GALLERY_DL
    job.settings.playlists = True
    with pytest.raises(RuntimeError, match="Pixiv links need gallery-dl"):
        job.expand("https://www.pixiv.net/en/users/1")


def test_the_saved_sign_in_goes_to_gallery_dl_for_pixiv_only(tmp_path):
    s = Settings(output_dir=str(tmp_path))
    pixiv_url = "https://www.pixiv.net/en/users/1"
    assert "-c" not in build_other_args("gallery-dl", pixiv_url, tmp_path, s)
    pixiv.save("secret-token", "someone")
    args = build_other_args("gallery-dl", pixiv_url, tmp_path, s)
    login = args[args.index("-c") + 1]
    assert login == str(pixiv.login_file())
    # Never on the command line itself.
    assert not any("secret-token" in a for a in args)
    # And not for any other site.
    assert "-c" not in build_other_args("gallery-dl", "https://www.deviantart.com/x", tmp_path, s)
    # It's a gallery-dl config file that sets only the Pixiv token.
    data = json.loads(pixiv.login_file().read_text(encoding="utf-8"))
    assert data["extractor"] == {"pixiv": {"refresh-token": "secret-token"}}


def test_the_r18_warning_gets_plain_words():
    from clipclaw import friendly

    line = "[pixiv][warning] No 'PHPSESSID' cookie set. Can detect only non R-18 'limit_sanity_level' works."
    assert "Use cookies from" in friendly.describe(line)


# ------------------------------------------------------------------ sign in


def test_the_sign_in_page_carries_a_pkce_challenge():
    url, verifier = pixiv.login_url()
    parts = urllib.parse.urlsplit(url)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == pixiv.LOGIN_URL
    query = dict(urllib.parse.parse_qsl(parts.query))
    expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    assert query == {"code_challenge": expected, "code_challenge_method": "S256", "client": "pixiv-android"}
    assert pixiv.login_url()[1] != verifier


@pytest.mark.parametrize("text", [
    CODE,
    f"  {CODE}\n",
    f"pixiv://account/login?code={CODE}&via=login",
    f"https://app-api.pixiv.net/web/v1/users/auth/pixiv/callback?state=abc123&code={CODE}",
    f"state=abc123&code={CODE}",
])
def test_the_code_is_found_in_whatever_was_copied(text):
    assert pixiv.parse_code(text) == CODE


@pytest.mark.parametrize("text", ["", "hello", "https://www.pixiv.net/en/", "code=", "a b c d e f g h i j k l"])
def test_anything_else_is_not_a_code(text):
    assert pixiv.parse_code(text) is None


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_the_code_is_swapped_for_a_token(monkeypatch):
    seen = {}

    def urlopen(req, timeout):
        seen["url"] = req.full_url
        seen["data"] = dict(urllib.parse.parse_qsl(req.data.decode()))
        seen["agent"] = req.get_header("User-agent")
        body = {"refresh_token": "rt", "access_token": "at", "user": {"name": "Some One", "account": "someone"}}
        return FakeResponse(json.dumps(body).encode())

    monkeypatch.setattr(pixiv.urllib.request, "urlopen", urlopen)
    assert pixiv.exchange(CODE, "verifier") == ("rt", "Some One")
    assert seen["url"] == pixiv.TOKEN_URL
    assert seen["data"]["code"] == CODE
    assert seen["data"]["code_verifier"] == "verifier"
    assert seen["data"]["grant_type"] == "authorization_code"
    assert seen["data"]["redirect_uri"] == pixiv.REDIRECT_URI
    assert seen["agent"].startswith("PixivAndroidApp/")


def test_an_expired_code_says_start_again(monkeypatch):
    def urlopen(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 400, "Bad Request", {},
                                     io.BytesIO(b'{"error": "invalid_grant"}'))

    monkeypatch.setattr(pixiv.urllib.request, "urlopen", urlopen)
    with pytest.raises(pixiv.SignInError, match="30 seconds"):
        pixiv.exchange(CODE, "verifier")


def test_sign_in_is_saved_and_signed_out():
    assert pixiv.signed_in() is None
    pixiv.save("rt", "someone")
    assert pixiv.signed_in() == "someone"
    pixiv.sign_out()
    assert pixiv.signed_in() is None
    pixiv.sign_out()  # twice is fine


def test_a_damaged_login_file_means_signed_out():
    pixiv.login_file().parent.mkdir(parents=True)
    pixiv.login_file().write_text("{not json", encoding="utf-8")
    assert pixiv.signed_in() is None
    assert pixiv.config_for_gallery_dl() is None


# ------------------------------------------------ pixiv:// links on Windows


def test_the_browser_hands_the_code_to_the_open_window():
    link = f"pixiv://account/login?code={CODE}&via=login"
    assert pixiv.handle_callback(["clipclaw", pixiv.CALLBACK_ARG, link]) == 0
    assert pixiv.take_callback() == CODE
    assert pixiv.take_callback() is None  # read once
    # Only pixiv: links with a code in them are taken.
    assert pixiv.handle_callback(["clipclaw", pixiv.CALLBACK_ARG, "https://evil.example/?code=" + CODE]) == 1
    assert pixiv.handle_callback(["clipclaw", pixiv.CALLBACK_ARG]) == 1
    assert pixiv.take_callback() is None


class FakeWinreg:
    """Just enough of winreg for HKEY_CURRENT_USER\\Software\\Classes."""

    HKEY_CURRENT_USER = "HKCU"
    REG_SZ = 1

    def __init__(self):
        self.keys = {}

    class Key:
        def __init__(self, reg, path):
            self.reg, self.path = reg, path

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def OpenKey(self, root, path):
        if path not in self.keys:
            raise OSError("missing")
        return self.Key(self, path)

    def CreateKey(self, root, path):
        # Like the real one, it makes the keys above it too.
        parts = path.split("\\")
        for n in range(3, len(parts) + 1):
            self.keys.setdefault("\\".join(parts[:n]), {})
        return self.Key(self, path)

    def SetValueEx(self, key, name, reserved, kind, value):
        self.keys[key.path][name] = value

    def QueryValueEx(self, key, name):
        if name not in self.keys[key.path]:
            raise OSError("no value")
        return self.keys[key.path][name], self.REG_SZ

    def DeleteKey(self, root, path):
        if any(k.startswith(path + "\\") for k in self.keys):
            raise OSError("has subkeys")
        if path not in self.keys:
            raise OSError("missing")
        del self.keys[path]


@pytest.fixture
def winreg(monkeypatch):
    reg = FakeWinreg()
    monkeypatch.setattr(paths, "system", lambda: "windows")
    monkeypatch.setattr(pixiv, "_winreg", lambda: reg)
    return reg


def test_clipclaw_takes_pixiv_links_only_while_signing_in(winreg):
    assert pixiv.register_handler()
    command = winreg.keys[pixiv.CLASSES_KEY + r"\shell\open\command"][""]
    assert command.endswith(f'-I -m clipclaw {pixiv.CALLBACK_ARG} "%1"')
    assert winreg.keys[pixiv.CLASSES_KEY]["URL Protocol"] == ""
    pixiv.unregister_handler()
    assert winreg.keys == {}


def test_another_programs_pixiv_links_are_left_alone(winreg):
    winreg.CreateKey(None, pixiv.CLASSES_KEY)
    key = winreg.CreateKey(None, pixiv.CLASSES_KEY + r"\shell\open\command")
    winreg.SetValueEx(key, "", 0, 1, r'"C:\Pixeval\Pixeval.exe" "%1"')
    before = json.dumps(winreg.keys, sort_keys=True)
    assert not pixiv.register_handler()
    pixiv.unregister_handler()
    assert json.dumps(winreg.keys, sort_keys=True) == before


def test_no_handler_off_windows(monkeypatch):
    monkeypatch.setattr(paths, "system", lambda: "linux")
    monkeypatch.setattr(pixiv, "_winreg", lambda: pytest.fail("touched the registry"))
    assert not pixiv.register_handler()
    pixiv.unregister_handler()


# ------------------------------------------------------------------ window


@pytest.fixture
def app(monkeypatch):
    tk = pytest.importorskip("tkinter")
    from clipclaw import gui

    monkeypatch.setattr(gui, "find_tools", lambda: None)
    # Tk objects left over from earlier tests' windows must be cleaned up
    # here, on the main thread. If the sign-in worker thread ends up doing
    # it, each one waits a second for a main loop that isn't running.
    gc.collect()
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("no display")
    yield gui.App(root)
    root.destroy()


def _settle(app, until, tries=200):
    import time

    for _ in range(tries):
        app.root.update()
        if until():
            return
        time.sleep(0.02)
    raise AssertionError("timed out")


def _find(widget, cls, text):
    for child in widget.winfo_children():
        if child.winfo_class() == cls and str(child.cget("text")) == text:
            return child
        found = _find(child, cls, text)
        if found is not None:
            return found
    return None


def test_the_sign_in_window_signs_in_and_out(app, monkeypatch):
    opened = []
    monkeypatch.setattr(webbrowser, "open", opened.append)
    monkeypatch.setattr(pixiv, "exchange", lambda code, verifier: ("rt", "someone") if code == CODE
                        else (_ for _ in ()).throw(pixiv.SignInError("bad code")))
    assert app.pixiv_note.cget("text") == "Not signed in. Pixiv links need this once."
    app.open_pixiv_sign_in()
    dlg = app.pixiv_dlg
    finish = _find(dlg, "TButton", "Finish")
    entry = finish.master.grid_slaves(row=0, column=1)[0]
    status = [w for w in dlg.winfo_children()[0].grid_slaves(row=5)][0]
    # A code before the page was opened can't work.
    entry.insert(0, f"pixiv://account/login?code={CODE}&via=login")
    finish.invoke()
    assert "Press Open Pixiv sign-in first" in status.cget("text")
    _find(dlg, "TButton", "Open Pixiv sign-in").invoke()
    assert opened and opened[0].startswith(pixiv.LOGIN_URL)
    finish.invoke()
    _settle(app, lambda: pixiv.signed_in() == "someone" and "Signed in as someone" in status.cget("text"))
    assert app.pixiv_note.cget("text") == "Signed in as someone."
    _find(dlg, "TButton", "Sign out").invoke()
    assert pixiv.signed_in() is None
    assert app.pixiv_note.cget("text") == "Not signed in. Pixiv links need this once."
    _find(dlg, "TButton", "Close").invoke()
    assert app.pixiv_dlg is None


def test_a_copied_callback_address_signs_in_by_itself(app, monkeypatch):
    monkeypatch.setattr(webbrowser, "open", lambda url: None)
    monkeypatch.setattr(pixiv, "exchange", lambda code, verifier: ("rt", "someone"))
    app.open_pixiv_sign_in()
    _find(app.pixiv_dlg, "TButton", "Open Pixiv sign-in").invoke()
    app.root.clipboard_clear()
    app.root.clipboard_append(f"https://app-api.pixiv.net/web/v1/users/auth/pixiv/callback?state=x&code={CODE}")
    _settle(app, lambda: pixiv.signed_in() == "someone")
