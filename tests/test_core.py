import sys
from pathlib import Path

import pytest

from clipclaw import tools
from clipclaw.downloader import (
    FORMAT_BEST,
    FORMAT_CONVERT,
    FORMAT_MP4,
    Tools,
    VideoInfo,
    build_ytdlp_command,
    converted_name,
    video_filter,
)
from clipclaw.settings import Settings

PLATFORMS = [
    ("windows", "x64"),
    ("windows", "arm64"),
    ("macos", "x64"),
    ("macos", "arm64"),
    ("linux", "x64"),
    ("linux", "arm64"),
]


@pytest.mark.parametrize("sysname,cpu", PLATFORMS)
def test_every_main_platform_gets_all_tools(sysname, cpu):
    provided = set()
    for pkg in tools.packages_for(sysname, cpu):
        provided.update(pkg.provides)
        assert pkg.url.startswith("https://")
    assert provided == set(tools.TOOLS)


def test_unknown_platform_gets_nothing():
    assert tools.packages_for("linux", "armv7l") == []


def test_parse_checksum_sums_file():
    text = "aaa\n" + "a" * 64 + "  other.zip\n" + "b" * 64 + " *wanted.zip\n"
    assert tools.parse_checksum(text, "wanted.zip") == "b" * 64


def test_parse_checksum_bare_hash():
    assert tools.parse_checksum("C" * 64 + "\n", "x.zip") == "c" * 64


def test_parse_checksum_powershell():
    text = "\r\nAlgorithm : SHA256\r\nHash      : " + "E" * 64 + "\r\nPath      : C:\\a\\deno.zip\r\n"
    assert tools.parse_checksum(text, "deno-x86_64-pc-windows-msvc.zip") == "e" * 64


def test_parse_checksum_missing():
    assert tools.parse_checksum("a" * 64 + "  other.zip\n" + "b" * 64 + "  b.zip", "x.zip") is None


def test_version_key_pins_tag():
    pkg = tools.packages_for("linux", "x64")[0]
    chain = [
        pkg.url,
        "https://github.com/yt-dlp/yt-dlp/releases/download/2026.12.06/yt-dlp_linux",
        "https://release-assets.githubusercontent.com/x/y?sig=1#etag",
    ]
    assert tools.version_key(pkg, chain).endswith("/2026.12.06/yt-dlp_linux")


def test_version_key_ffmpeg_uses_final_url_without_query():
    pkg = [p for p in tools.packages_for("linux", "x64") if p.key == "ffmpeg"][0]
    chain = [pkg.url, "https://release-assets.githubusercontent.com/a/uuid-1?sig=abc#0xETAG"]
    assert tools.version_key(pkg, chain) == "https://release-assets.githubusercontent.com/a/uuid-1#0xETAG"


def _tools():
    return Tools(Path("/b/yt-dlp"), Path("/b/ffmpeg"), Path("/b/ffprobe"), Path("/b/deno"))


def test_ytdlp_command_modes(tmp_path):
    convert = build_ytdlp_command(_tools(), "U", Settings(output_dir=str(tmp_path)), tmp_path, tmp_path / "f")
    assert FORMAT_CONVERT in convert and "res:1080,fps" in convert
    assert convert[-2:] == ["--", "U"]
    assert "deno:/b/deno" in convert or any(a.startswith("deno:") for a in convert)

    best = build_ytdlp_command(
        _tools(), "U", Settings(output_dir=str(tmp_path), convert_1080p50=False), tmp_path, tmp_path / "f"
    )
    assert FORMAT_BEST in best and "mp4" not in best

    mp4 = build_ytdlp_command(
        _tools(), "U", Settings(output_dir=str(tmp_path), convert_1080p50=False, quality="mp4"),
        tmp_path, tmp_path / "f",
    )
    assert FORMAT_MP4 in mp4 and "--merge-output-format" in mp4


def test_filters():
    landscape = VideoInfo(1280, 720, 10, True)
    vertical = VideoInfo(1080, 1920, 10, True)
    assert "transpose" not in video_filter(landscape, "rotate")
    assert video_filter(vertical, "rotate").startswith("transpose=clock,")
    assert "transpose" not in video_filter(vertical, "pillarbox")
    for f in (video_filter(landscape, "rotate"), video_filter(vertical, "pillarbox")):
        assert "fps=50" in f and "pad=1920:1080" in f


def test_defaults():
    s = Settings(output_dir="x")
    assert s.convert_1080p50 is True
    assert s.quality == "best"
    assert s.vertical == "rotate"
    assert Settings(output_dir="x", quality="junk").quality == "best"


def test_converted_name():
    assert converted_name(Path("/x/My clip [abc].webm")) == "My clip [abc] [1080p50].mp4"


def test_version_compare():
    from clipclaw.selfupdate import is_newer, parse_version

    assert is_newer("0.1.10", "0.1.9")
    assert is_newer("1.0", "0.9.9")
    assert not is_newer("0.1.2", "0.1.2")
    assert not is_newer("0.1.1", "0.1.2")
    assert not is_newer("0.2.0rc1", "0.1.2")  # pre-releases never prompt
    assert parse_version("junk") is None


def test_check_is_quiet_offline(monkeypatch):
    from clipclaw import selfupdate

    def boom():
        raise OSError("offline")

    monkeypatch.delenv("CLIPCLAW_NO_SELF_UPDATE", raising=False)
    monkeypatch.setattr(selfupdate, "fetch_latest", boom)
    assert selfupdate.check() is None
    monkeypatch.setattr(selfupdate, "fetch_latest", lambda: ("999.0", "https://x/clipclaw.whl"))
    assert selfupdate.check() == ("999.0", "https://x/clipclaw.whl")
    monkeypatch.setattr(selfupdate, "fetch_latest", lambda: ("0.0.1", ""))
    assert selfupdate.check() is None


def test_installer_is_bundled_in_source_tree():
    from pathlib import Path

    assert (Path(__file__).parent.parent / "install-clipclaw.bat").is_file()


def test_feedback_body_has_system_info_and_fits():
    from clipclaw import feedback

    body = feedback.build_body("Download failed on this link")
    assert body.startswith(b"Download failed on this link")
    assert b"User: " in body and b"Name:" not in body
    named = feedback.build_body("Hi", "  Sam  ")
    assert b"Name: Sam\n" in named and b"User: " in named
    assert b"ClipClaw " in body and b"Python " in body
    long = feedback.build_body("x" * 10000)
    assert len(long) <= feedback.MAX_BYTES and b"[cut off]" in long


def test_feedback_rejects_empty():
    from clipclaw import feedback

    with pytest.raises(ValueError):
        feedback.send(kind="bug", text="   ")


def test_feedback_refuses_scanner_style_calls(monkeypatch):
    from clipclaw import feedback

    monkeypatch.setattr(feedback, "NTFY_URL", "http://127.0.0.1:9/never")
    for bad in ("1", "/tmp/pp-fuzz", "test"):
        with pytest.raises(TypeError):
            feedback.send(bad, bad, bad)  # positional calls are rejected
        with pytest.raises(ValueError):
            feedback.send(kind=bad, text=bad, name=bad)  # unknown kind


def test_feedback_log_is_trimmed_and_scrubbed():
    from pathlib import Path
    from clipclaw import feedback

    home = str(Path.home())
    log = "\n".join(f"line {i} saved to {home}/Downloads/clip{i}.mp4" for i in range(500))
    body = feedback.build_body("It broke", "Sam", log)
    assert len(body) <= feedback.MAX_BYTES
    text = body.decode()
    assert text.startswith("It broke\n\n--- Log ---\n[")
    assert "line 499 saved to ~/Downloads/clip499.mp4" in text  # newest kept
    assert "line 0 " not in text and "earlier lines left out" in text
    assert home not in text
    assert text.rstrip().splitlines()[-1].startswith("User: ")
    assert "--- Log ---" not in feedback.build_body("Hi", "", "").decode()


def test_redirects_must_stay_on_https():
    import urllib.error

    tools._require_https("https://example.com/a")
    for bad in ("http://example.com/a", "ftp://example.com/a", "file:///etc/passwd"):
        with pytest.raises(urllib.error.URLError):
            tools._require_https(bad)


def test_path_search_ignores_current_folder(tmp_path, monkeypatch):
    import os
    import stat

    from clipclaw import paths

    name = paths.exe_name("yt-dlp")
    here = tmp_path / "here"
    real = tmp_path / "bin"
    here.mkdir()
    real.mkdir()
    for folder in (here, real):
        exe = folder / name
        exe.write_text("")
        exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
    monkeypatch.chdir(here)
    monkeypatch.setenv("PATH", os.pathsep.join(["", ".", "relative", str(real)]))
    assert tools._search_path("yt-dlp") == real / name
    monkeypatch.setenv("PATH", os.pathsep.join(["", "."]))
    assert tools._search_path("yt-dlp") is None


@pytest.mark.skipif(not sys.platform.startswith("win"), reason="cmd.exe quoting is Windows-only")
def test_installer_command_survives_odd_temp_paths(tmp_path):
    import subprocess

    from clipclaw import selfupdate

    folder = tmp_path / "Tom&Jerry (Work)"
    folder.mkdir()
    marker = tmp_path / "ran.txt"
    bat = folder / "install-clipclaw.bat"
    bat.write_text(f'@echo off\r\necho ok> "{marker}"\r\n')
    subprocess.run(selfupdate.installer_command(bat), check=True, timeout=60)
    assert marker.read_text().strip() == "ok"


def test_base_python_reads_pyvenv_cfg(tmp_path, monkeypatch):
    from clipclaw import selfupdate

    venv = tmp_path / "venv"
    home = tmp_path / "Python314"
    venv.mkdir()
    home.mkdir()
    monkeypatch.setattr(sys, "prefix", str(venv))
    # Not a venv: nothing to report.
    assert selfupdate.base_python() is None
    (venv / "pyvenv.cfg").write_text(f"home = {home}\ninclude-system-site-packages = false\n")
    # The folder has no python.exe, so don't hand the installer a bad path.
    assert selfupdate.base_python() is None
    (home / "python.exe").write_text("")
    assert selfupdate.base_python() == home / "python.exe"


def test_update_button_passes_the_venv_python(tmp_path, monkeypatch):
    from clipclaw import selfupdate

    envs = []
    monkeypatch.setattr(selfupdate, "installer_path", lambda: tmp_path / "src.bat")
    (tmp_path / "src.bat").write_text("@echo off\r\n")
    monkeypatch.setattr(selfupdate.tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr(selfupdate, "base_python", lambda: tmp_path / "python.exe")
    monkeypatch.setattr(selfupdate.subprocess, "Popen", lambda cmd, env, **kw: envs.append(env))
    monkeypatch.setattr(selfupdate.paths, "windows_tool", lambda name: name)
    selfupdate.launch_windows_installer()
    assert envs[0]["CLIPCLAW_UPDATE"] == "1"
    assert envs[0]["CLIPCLAW_PY"] == str(tmp_path / "python.exe")
    monkeypatch.setattr(selfupdate, "base_python", lambda: None)
    monkeypatch.setenv("CLIPCLAW_PY", "stale")
    selfupdate.launch_windows_installer()
    # A CLIPCLAW_PY left in the environment must not reach the installer.
    assert "CLIPCLAW_PY" not in envs[1]
