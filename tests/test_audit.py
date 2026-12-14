"""Fixes from the final audit (Dec 2026)."""

import base64
import io
import json
import os
import queue
import sys
import textwrap
import time
import types
import zlib
from pathlib import Path

import pytest

from clipclaw import downloader, paths, reportcrypto, reportkeys, selfupdate, settings as settings_mod, tools
from clipclaw.settings import Settings


# ---------------------------------------------------------------- reports


@pytest.fixture
def keypair():
    return reportcrypto.generate_keypair()


def _seal(raw: bytes, pub: str) -> str:
    """An armored report around raw bytes, as anyone holding the public key
    could make one."""
    import nacl.public as p

    sealed = p.SealedBox(p.PublicKey(base64.b64decode(pub))).encrypt(raw)
    b64 = base64.b64encode(sealed).decode()
    return "\n".join([reportcrypto.BEGIN.format(kid=reportcrypto.key_id(pub)), *textwrap.wrap(b64, 76),
                      reportcrypto.END])


def test_armor_search_is_fast_on_hostile_text():
    # The old pattern took 16 seconds on 4,000 spaces and grew with the cube.
    hostile = "-----BEGIN CLIPCLAW REPORT v1 abcdef12-----" + " " * 200_000 + "x"
    many = ("-----BEGIN CLIPCLAW REPORT v1 abcdef12-----" + "A" * 50) * 5_000
    start = time.monotonic()
    assert reportcrypto.find_armored(hostile) is None
    assert reportcrypto.find_armored(many) is None
    assert time.monotonic() - start < 2


def test_armor_still_found_with_windows_line_endings(keypair):
    priv, pub = keypair
    armored = reportcrypto.encrypt("hello", pub).replace("\n", "\r\n")
    assert reportcrypto.decrypt("Name: x\r\n" + armored + "\r\n", [priv]) == "hello"


@pytest.mark.parametrize(
    "raw,match",
    [
        (b"not zlib at all", "damaged"),
        (zlib.compress(b"cut short" * 50)[:-6], "ends early"),
        (zlib.compress(b"\xff\xfe not utf-8"), "damaged"),
        (zlib.compress(b"\0" * 5_000_000, 9), "too large"),
    ],
)
def test_crafted_reports_are_refused_not_crashed(keypair, raw, match):
    priv, pub = keypair
    armored = _seal(raw, pub)
    with pytest.raises(ValueError, match=match):
        reportcrypto.decrypt(armored, [priv])
    # clipclaw-decrypt shows the problem and carries on with the next report.
    assert "[can't decrypt:" in reportkeys._show(armored, [priv])


def test_decrypt_file_that_is_missing_exits_cleanly(tmp_path, keypair):
    priv, _ = keypair
    key = tmp_path / "k.key"
    key.write_text(priv + "\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="Can't read"):
        reportkeys.decrypt_main([str(tmp_path / "nope.txt"), "--key", str(key)])


def test_decrypt_output_never_crashes_on_odd_characters(monkeypatch):
    raw = io.BytesIO()
    out = io.TextIOWrapper(raw, encoding="cp1252")  # Windows, output sent to a file
    monkeypatch.setattr(sys, "stdout", out)
    reportkeys._printable_stdout()
    print("report \U0001F600 \u4e2d\u6587")
    out.flush()
    assert raw.getvalue() == ("report ? ??" + os.linesep).encode()


# ---------------------------------------------------------------- settings


def _write_settings(tmp_path, monkeypatch, data):
    monkeypatch.setenv("CLIPCLAW_CONFIG_DIR", str(tmp_path))
    settings_mod._file().write_text(json.dumps(data), encoding="utf-8")


@pytest.mark.parametrize("data", [None, [], "text", 5])
def test_settings_file_that_isnt_an_object_gives_defaults(tmp_path, monkeypatch, data):
    _write_settings(tmp_path, monkeypatch, data)
    s = settings_mod.load()
    assert s.convert_1080p50 and s.output_dir


def test_settings_values_of_the_wrong_type_fall_back(tmp_path, monkeypatch):
    _write_settings(tmp_path, monkeypatch, {
        "output_dir": 42, "convert_1080p50": "no", "gpu_encode": False,
        "cookies_browser": ["firefox"], "feedback_name": None, "quality": "mp4",
    })
    s = settings_mod.load()
    assert isinstance(s.output_dir, str) and s.output_dir
    assert s.convert_1080p50 is True  # "no" ignored, default kept
    assert s.gpu_encode is False  # right type, kept
    assert s.cookies_browser == "" and s.feedback_name == ""
    assert s.quality == "mp4"


def test_settings_save_leaves_no_temp_file(tmp_path, monkeypatch):
    monkeypatch.setenv("CLIPCLAW_CONFIG_DIR", str(tmp_path))
    settings_mod.save(Settings(output_dir="D", audio_only=True))
    assert settings_mod.load().audio_only
    assert [p.name for p in tmp_path.iterdir()] == ["settings.json"]


# ---------------------------------------------------------------- tools


@pytest.mark.parametrize("data", [[], "x", {"yt-dlp": "abc"}, {"ffmpeg": {"key": 5}}])
def test_odd_manifest_counts_as_nothing_installed(tmp_path, monkeypatch, data):
    monkeypatch.setenv("CLIPCLAW_DATA_DIR", str(tmp_path))
    (tmp_path / "manifest.json").write_text(json.dumps(data), encoding="utf-8")
    assert tools._load_manifest() == {}


def test_manifest_round_trip(tmp_path, monkeypatch):
    monkeypatch.setenv("CLIPCLAW_DATA_DIR", str(tmp_path))
    tools._save_manifest({"deno": {"key": "https://x/v2"}})
    assert tools._load_manifest() == {"deno": {"key": "https://x/v2"}}
    assert [p.name for p in tmp_path.iterdir()] == ["manifest.json"]


@pytest.mark.parametrize("cpu", ["x64", "arm64"])
def test_every_download_needs_a_checksum(cpu):
    for sysname in ("windows", "macos", "linux"):
        for pkg in tools.packages_for(sysname, cpu):
            assert pkg.checksum_required, (sysname, cpu, pkg.key)


def test_windows_programs_run_by_full_path(monkeypatch):
    monkeypatch.setenv("SystemRoot", r"D:\Win")
    assert paths.windows_tool("cmd.exe") == str(Path(r"D:\Win") / "System32" / "cmd.exe")
    cmd = selfupdate.installer_command(Path(r"C:\Temp\install-clipclaw.bat"))
    assert cmd.startswith('"' + paths.windows_tool("cmd.exe") + '" /d /s /c ""')


# ---------------------------------------------------------------- ffprobe


def _fake_ffprobe(tmp_path: Path, script: str) -> Path:
    exe = tmp_path / "ffprobe"
    exe.write_text(f"#!{sys.executable}\nimport sys\n{script}\n", encoding="utf-8")
    exe.chmod(0o755)
    return exe


@pytest.mark.skipif(os.name == "nt", reason="the fake ffprobe is a script with a shebang")
def test_probe_failure_says_why_even_with_odd_bytes(tmp_path):
    exe = _fake_ffprobe(
        tmp_path,
        "sys.stderr.buffer.write(b'clip \\xf0\\x9f\\x98\\x80 \\x81.mkv: Invalid data found\\n'); sys.exit(1)",
    )
    with pytest.raises(RuntimeError, match="Invalid data found"):
        downloader.probe(exe, tmp_path / "clip.mkv")


@pytest.mark.skipif(os.name == "nt", reason="the fake ffprobe is a script with a shebang")
def test_probe_survives_odd_metadata(tmp_path):
    answer = {
        "streams": [{"codec_type": "video", "width": 1080, "height": 1920, "tags": {"rotate": "abc"}}],
        "format": {"duration": "N/A"},
    }
    exe = _fake_ffprobe(tmp_path, f"print({json.dumps(json.dumps(answer))})")
    info = downloader.probe(exe, tmp_path / "x.mp4")
    assert (info.width, info.height, info.duration) == (1080, 1920, 0.0)

    exe = _fake_ffprobe(tmp_path, "print('{\"streams\": [{\"codec_type\": \"video\"}]}')")
    with pytest.raises(RuntimeError, match="size"):
        downloader.probe(exe, tmp_path / "x.mp4")


# ---------------------------------------------------------------- window


def _import_gui(monkeypatch):
    """clipclaw.gui, with a stand-in tkinter where Python has none."""
    try:
        import tkinter  # noqa: F401
    except ImportError:
        fake = types.ModuleType("tkinter")
        fake.TclError = type("TclError", (Exception,), {})
        for sub in ("filedialog", "messagebox", "ttk"):
            mod = types.ModuleType("tkinter." + sub)
            setattr(fake, sub, mod)
            monkeypatch.setitem(sys.modules, "tkinter." + sub, mod)
        monkeypatch.setitem(sys.modules, "tkinter", fake)
        monkeypatch.delitem(sys.modules, "clipclaw.gui", raising=False)
    from clipclaw import gui

    return gui


def test_event_loop_keeps_running_after_an_error(monkeypatch):
    gui = _import_gui(monkeypatch)
    handled, logged, booked = [], [], []

    def handle(event):
        if event[0] == "boom":
            raise KeyError("surprise")
        handled.append(event)

    app = types.SimpleNamespace(
        events=queue.Queue(),
        root=types.SimpleNamespace(after=lambda ms, fn: booked.append(ms)),
        _handle_event=handle,
        _log=logged.append,
        _poll=lambda: None,
    )
    for event in (("boom",), ("log", "next")):
        app.events.put(event)
    gui.App._poll(app)
    assert handled == [("log", "next")]
    assert booked == [gui.POLL_MS]
    assert "surprise" in logged[0]
