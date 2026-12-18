"""gallery-dl, you-get and Instaloader: which links go to them, how they're
installed, and how ClipClaw runs them and hands links between tools.

The tools themselves are stand-ins: small Python modules in a folder laid
out the way pip --target lays it out, run through extras.run_command the
same way as the real ones."""

import sys
import textwrap
from pathlib import Path

import pytest

from clipclaw import extras, router, tools
from clipclaw.downloader import Job, Tools, build_other_args
from clipclaw.settings import Settings

ALL = set(extras.EXTRA_TOOLS)


# ------------------------------------------------------------------ router


@pytest.mark.parametrize("url,expected", [
    ("https://www.youtube.com/watch?v=abc", "yt-dlp"),
    ("https://vimeo.com/123", "yt-dlp"),
    ("https://www.pixiv.net/en/artworks/112233445", "gallery-dl"),
    ("https://www.pixiv.net/en/users/17089516/illustrations", "gallery-dl"),
    ("https://www.deviantart.com/someone/art/thing-123", "gallery-dl/yt-dlp"),
    ("https://imgur.com/a/AbCdE", "gallery-dl/yt-dlp"),
    ("https://imgur.com/gallery/AbCdE", "gallery-dl/yt-dlp"),
    ("https://imgur.com/AbCdE", "yt-dlp/gallery-dl"),
    ("https://i.imgur.com/AbCdE.jpg", "gallery-dl/yt-dlp"),
    ("https://www.reddit.com/gallery/1abcde", "gallery-dl/yt-dlp"),
    ("https://www.reddit.com/r/pics/comments/1abcde/title/", "yt-dlp/gallery-dl"),
    ("https://x.com/someone/status/1860000000000000000", "yt-dlp/gallery-dl"),
    ("https://twitter.com/someone/status/1", "yt-dlp/gallery-dl"),
    ("https://www.instagram.com/p/C1a2b3c4d5e/", "Instaloader/yt-dlp"),
    ("https://www.instagram.com/someone/p/C1a2b3c4d5e/", "Instaloader/yt-dlp"),
    ("https://www.instagram.com/reel/C1a2b3c4d5e/", "yt-dlp/Instaloader"),
    ("https://www.instagram.com/nasa/", "Instaloader/yt-dlp"),
    ("https://www.instagram.com/stories/nasa/", "Instaloader/yt-dlp"),
    ("https://www.instagram.com/explore/", "yt-dlp"),
    ("https://v.youku.com/v_show/id_XNjAwMDAwMDAw.html", "you-get/yt-dlp"),
    ("https://www.iqiyi.com/v_19rr7p.html", "you-get/yt-dlp"),
    ("https://www.bilibili.com/video/BV1xx411c7mD", "yt-dlp/you-get"),
    ("https://notpixiv.net/x", "yt-dlp"),
    ("not a link", "yt-dlp"),
])
def test_each_link_goes_to_the_tool_that_suits_it(url, expected):
    assert router.label(router.chain(url, True, ALL)) == expected


def test_off_missing_or_live_means_yt_dlp_only():
    url = "https://www.pixiv.net/en/artworks/1"
    assert router.label(router.chain(url, False, ALL)) == "yt-dlp"
    assert router.label(router.chain(url, True, ALL, live=True)) == "yt-dlp"
    assert router.label(router.chain(url, True, {"you-get"})) == "yt-dlp"
    insta = "https://www.instagram.com/p/C1a2b3c4d5e/"
    assert router.label(router.chain(insta, True, {"gallery-dl"})) == "yt-dlp"


def test_gallery_dl_tries_unsupported_links_only():
    steps = router.chain("https://example.com/page", True, ALL)
    assert [s.tool for s in steps] == ["yt-dlp", "gallery-dl"]
    assert router.passes_on(steps[1], "ERROR: Unsupported URL: https://example.com/page")
    assert not router.passes_on(steps[1], "ERROR: HTTP Error 403: Forbidden")
    # The site-specific ones take over after any failure.
    steps = router.chain("https://x.com/a/status/1", True, ALL)
    assert router.passes_on(steps[1], "ERROR: [twitter] 1: No video could be found in this tweet")


@pytest.mark.parametrize("url,target,kind", [
    ("https://www.instagram.com/p/C1a2b3c4d5e/", "-C1a2b3c4d5e", "post"),
    ("https://instagram.com/reel/C1a2b3c4d5e/?igsh=xyz", "-C1a2b3c4d5e", "post"),
    ("https://www.instagram.com/nasa/", "nasa", "profile"),
    ("https://www.instagram.com/stories/nasa/1234/", "nasa", "stories"),
])
def test_instagram_links_become_instaloader_targets(url, target, kind):
    t = router.instagram_target(url)
    assert (t.target, t.kind) == (target, kind)


# ------------------------------------------------------------------ install


def _fake_lib(lib: Path, module: str, project: str, version: str, main: str) -> None:
    pkg = lib / module
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("")
    (pkg / "__main__.py").write_text(textwrap.dedent(main))
    dist = lib / f"{module}-{version}.dist-info"
    dist.mkdir()
    (dist / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {project}\nVersion: {version}\n")


def test_installed_versions_are_read_from_pip_metadata(tmp_path):
    _fake_lib(tmp_path, "gallery_dl", "gallery-dl", "1.32.22", "")
    assert extras.installed_version(extras.BY_TOOL["gallery-dl"], tmp_path) == "1.32.22"
    assert extras.installed_version(extras.BY_TOOL["you-get"], tmp_path) == ""


def test_pip_only_uses_pypi_and_ready_made_wheels(tmp_path):
    cmd = extras.pip_command(tmp_path, ["gallery-dl"])
    assert cmd[1:5] == ["-s", "-m", "pip", "install"]
    assert "--isolated" in cmd
    assert cmd[cmd.index("--index-url") + 1] == "https://pypi.org/simple"
    assert cmd[cmd.index("--only-binary") + 1] == ":all:"
    assert cmd[cmd.index("--target") + 1] == str(tmp_path)
    assert cmd[-2:] == ["--", "gallery-dl"]
    assert "--no-deps" in extras.pip_command(tmp_path, ["you-get"], no_deps=True)


def test_up_to_date_copies_skip_pip(tmp_path, monkeypatch):
    monkeypatch.setenv("CLIPCLAW_DATA_DIR", str(tmp_path))
    for e in extras.EXTRAS:
        _fake_lib(extras.lib_dir(), e.module, e.project, "1.0", "")
    monkeypatch.setattr(extras, "latest_version", lambda project: "1.0")
    monkeypatch.setattr(extras, "install", lambda log: pytest.fail("pip ran"))
    result = extras.update(lambda m: None)
    assert {t: (s.state, s.version) for t, s in result.items()} == {t: ("ok", "1.0") for t in ALL}


def test_a_failed_update_keeps_the_working_copy(tmp_path, monkeypatch):
    monkeypatch.setenv("CLIPCLAW_DATA_DIR", str(tmp_path))
    for e in extras.EXTRAS:
        _fake_lib(extras.lib_dir(), e.module, e.project, "1.0", "")
    monkeypatch.setattr(extras, "latest_version", lambda project: "2.0")
    monkeypatch.setattr(extras, "has_pip", lambda: True)
    monkeypatch.setattr(extras, "_pip", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("ERROR: no wheel")))
    result = extras.update(lambda m: None)
    assert all(s.state == "error" and s.path and s.version == "1.0" for s in result.values())
    assert set(extras.available()) == ALL
    assert not extras.lib_dir().with_name("pylib.new").exists()


def _fake_pip_wheel(folder: Path, version: str = "99.0") -> Path:
    """A wheel holding a pip that only answers --version."""
    import zipfile

    wheel = folder / f"pip-{version}-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w") as z:
        z.writestr("pip/__init__.py", "")
        z.writestr("pip/__main__.py", f"print('pip {version}')\n")
    return wheel


def test_without_pip_it_runs_the_wheel_that_came_with_python(tmp_path, monkeypatch):
    monkeypatch.setenv("CLIPCLAW_DATA_DIR", str(tmp_path))
    wheel = _fake_pip_wheel(tmp_path)
    monkeypatch.setattr(extras, "has_pip", lambda: False)
    monkeypatch.setattr(extras, "bundled_pip_wheel", lambda: wheel)
    monkeypatch.setattr(extras, "pypi_pip_wheel", lambda log: pytest.fail("went to PyPI"))
    lines = []
    runner = extras.pip_runner(lines.append)
    assert runner == [str(wheel / "pip")]
    assert "no pip" in lines[0]
    cmd = extras.pip_command(tmp_path, ["gallery-dl"], runner=runner)
    assert cmd[1:4] == ["-s", str(wheel / "pip"), "install"]
    assert cmd[cmd.index("--index-url") + 1] == "https://pypi.org/simple"


def test_bundled_pip_wheel_is_found():
    # Python's own ensurepip ships one, unless a Linux distribution moved it.
    wheel = extras.bundled_pip_wheel()
    if wheel is not None:
        assert wheel.name.startswith("pip-") and wheel.is_file()


class _FakePyPI:
    def __init__(self, sha):
        import json

        self.body = json.dumps({"info": {"version": "99.0"}, "urls": [
            {"packagetype": "sdist", "filename": "pip-99.0.tar.gz", "url": "https://x/pip.tar.gz",
             "digests": {"sha256": "0"}},
            {"packagetype": "bdist_wheel", "filename": "pip-99.0-py3-none-any.whl",
             "url": "https://files.pythonhosted.org/pip-99.0-py3-none-any.whl", "digests": {"sha256": sha}},
        ]}).encode()

    def open(self, request, timeout=None):
        import io

        assert request.full_url == "https://pypi.org/pypi/pip/json"
        return io.BytesIO(self.body)


def _fake_download(source: Path):
    import hashlib
    import shutil

    def download(url, dest, label, progress=None):
        assert url.startswith("https://files.pythonhosted.org/")
        shutil.copyfile(source, dest)
        return hashlib.sha256(Path(dest).read_bytes()).hexdigest()
    return download


def test_without_any_pip_it_fetches_one_from_pypi_and_checks_it(tmp_path, monkeypatch):
    monkeypatch.setenv("CLIPCLAW_DATA_DIR", str(tmp_path / "data"))
    import hashlib

    source = _fake_pip_wheel(tmp_path)
    sha = hashlib.sha256(source.read_bytes()).hexdigest()
    monkeypatch.setattr(extras, "has_pip", lambda: False)
    monkeypatch.setattr(extras, "bundled_pip_wheel", lambda: None)
    monkeypatch.setattr(tools, "_opener", lambda *a, **k: _FakePyPI(sha))
    monkeypatch.setattr(tools, "download", _fake_download(source))
    runner = extras.pip_runner(lambda m: None)
    kept = extras.pip_wheel_dir() / source.name
    assert runner == [str(kept / "pip")]
    assert sorted(p.name for p in extras.pip_wheel_dir().iterdir()) == [source.name]
    # Already there and still matching: not downloaded again.
    monkeypatch.setattr(tools, "download", lambda *a, **k: pytest.fail("downloaded again"))
    assert extras.pip_runner(lambda m: None) == runner


def test_a_pip_download_that_fails_its_checksum_is_thrown_away(tmp_path, monkeypatch):
    monkeypatch.setenv("CLIPCLAW_DATA_DIR", str(tmp_path / "data"))
    for e in extras.EXTRAS:
        _fake_lib(extras.lib_dir(), e.module, e.project, "1.0", "")
    source = _fake_pip_wheel(tmp_path)
    monkeypatch.setattr(extras, "latest_version", lambda project: "2.0")
    monkeypatch.setattr(extras, "has_pip", lambda: False)
    monkeypatch.setattr(extras, "bundled_pip_wheel", lambda: None)
    monkeypatch.setattr(tools, "_opener", lambda *a, **k: _FakePyPI("f" * 64))
    monkeypatch.setattr(tools, "download", _fake_download(source))
    lines = []
    result = extras.update(lines.append)
    assert all(s.state == "error" and s.version == "1.0" for s in result.values())
    assert any(extras.NO_PIP in line and "checksum" in line for line in lines)
    assert list(extras.pip_wheel_dir().iterdir()) == []
    assert set(extras.available()) == ALL


def test_turned_off_they_are_left_alone(tmp_path, monkeypatch):
    monkeypatch.setenv("CLIPCLAW_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(extras, "latest_version", lambda project: pytest.fail("went online"))
    result = extras.update(lambda m: None, enabled=False)
    assert {s.state for s in result.values()} == {"off"}


def test_the_tools_list_shows_all_seven():
    assert tools.SHOWN_TOOLS == ("yt-dlp", "ffmpeg", "ffprobe", "deno", "gallery-dl", "you-get", "Instaloader")


# ------------------------------------------------------------------ commands


def test_gallery_dl_ignores_your_config_and_uses_cookies(tmp_path):
    s = Settings(output_dir=str(tmp_path), cookies_browser="firefox")
    args = build_other_args("gallery-dl", "https://www.pixiv.net/x", tmp_path, s)
    assert args[:2] == ["--config-ignore", "--no-colors"]
    assert args[args.index("-d") + 1] == str(tmp_path)
    assert args[args.index("--cookies-from-browser") + 1] == "firefox"
    assert args[-2:] == ["--", "https://www.pixiv.net/x"]


def test_instaloader_saves_into_an_instagram_folder(tmp_path):
    s = Settings(output_dir=str(tmp_path), cookies_browser="chrome", audio_only=True)
    args = build_other_args("Instaloader", "https://www.instagram.com/p/AbC/", tmp_path, s)
    assert args[args.index("--dirname-pattern") + 1] == str(tmp_path / "Instagram" / "{profile}")
    assert args[args.index("--load-cookies") + 1] == "chrome"
    assert "--no-pictures" in args
    assert args[-2:] == ["--", "-AbC"]


def test_you_get_takes_playlists_when_asked(tmp_path):
    args = build_other_args("you-get", "https://v.youku.com/x", tmp_path, Settings(playlists=True))
    assert args[:3] == ["--no-caption", "-o", str(tmp_path)]
    assert "--playlist" in args


# ------------------------------------------------------------------ running

# A stand-in gallery-dl: saves two files under -d, prints their paths the
# way output.mode=pipe does, and "# path" for one it already had.
FAKE_GALLERY_DL = """
import os, sys
args = sys.argv[1:]
base = args[args.index("-d") + 1]
url = args[-1]
if "unknown" in url:
    print("[gallery-dl][error] No suitable extractor found for", url, file=sys.stderr)
    sys.exit(64)
folder = os.path.join(base, "pixiv", "123 someone")
os.makedirs(folder, exist_ok=True)
for name in ("1_p0.jpg", "1_p1.png"):
    path = os.path.join(folder, name)
    with open(path, "wb") as f:
        f.write(b"x")
    print(path, flush=True)
print("# " + path, flush=True)
"""


def _job(tmp_path, logs, **settings):
    lib = tmp_path / "lib"
    _fake_lib(lib, "gallery_dl", "gallery-dl", "1.0", FAKE_GALLERY_DL)
    fake = Path(sys.executable)
    s = Settings(output_dir=str(tmp_path / "out"), **settings)
    return Job(Tools(fake, fake, fake, None, {"gallery-dl": lib}), s, log=logs.append, progress=lambda *a: None)


def test_gallery_links_go_straight_to_gallery_dl(tmp_path, monkeypatch):
    logs = []
    job = _job(tmp_path, logs, convert_1080p50=False)
    monkeypatch.setattr(job, "_run_ytdlp", lambda *a, **k: pytest.fail("asked yt-dlp"))
    files = job.run("https://www.pixiv.net/en/artworks/1")
    folder = tmp_path / "out" / "pixiv" / "123 someone"
    assert files == [folder / "1_p0.jpg", folder / "1_p1.png"]
    assert "Already saved: 1_p1.png" in logs


def test_gallery_dl_takes_links_yt_dlp_doesnt_support(tmp_path, monkeypatch):
    logs = []
    job = _job(tmp_path, logs, convert_1080p50=False)

    def unsupported(*a, **k):
        raise RuntimeError("ERROR: Unsupported URL: https://example.com/gallery")

    monkeypatch.setattr(job, "_run_ytdlp", unsupported)
    files = job.run("https://example.com/gallery")
    assert len(files) == 2
    assert "yt-dlp couldn't download this link, so trying gallery-dl." in logs


def test_when_both_fail_both_errors_are_kept(tmp_path, monkeypatch):
    job = _job(tmp_path, [], convert_1080p50=False)
    monkeypatch.setattr(job, "_run_ytdlp", lambda *a, **k: (_ for _ in ()).throw(
        RuntimeError("ERROR: Unsupported URL: https://unknown.example/x")))
    with pytest.raises(RuntimeError) as err:
        job.run("https://unknown.example/x")
    assert "yt-dlp: ERROR: Unsupported URL" in str(err.value)
    assert "gallery-dl: gallery-dl doesn't support this link" in str(err.value)


def test_other_yt_dlp_errors_are_not_passed_on(tmp_path, monkeypatch):
    job = _job(tmp_path, [], convert_1080p50=False)
    monkeypatch.setattr(job, "_run_ytdlp", lambda *a, **k: (_ for _ in ()).throw(
        RuntimeError("ERROR: HTTP Error 404: Not Found")))
    with pytest.raises(RuntimeError, match="404"):
        job.run("https://example.com/video")
    assert not (tmp_path / "out" / "pixiv").exists()


def test_audio_only_leaves_the_pictures_out(tmp_path, monkeypatch):
    logs = []
    job = _job(tmp_path, logs, audio_only=True)
    files = job.run("https://www.pixiv.net/en/artworks/1")
    assert files == []
    assert "Left out 2 pictures, because Audio only is on." in logs
    # The temp folder is gone and nothing else was left behind.
    assert not any(p.name.startswith(".clipclaw-") for p in (tmp_path / "out").iterdir())


def test_converting_moves_pictures_into_the_same_folders(tmp_path):
    job = _job(tmp_path, [])
    files = job.run("https://www.pixiv.net/en/artworks/1")
    folder = tmp_path / "out" / "pixiv" / "123 someone"
    assert files == [folder / "1_p0.jpg", folder / "1_p1.png"]
    assert all(f.is_file() for f in files)


def test_playlist_reading_skips_yt_dlp_for_other_tools(tmp_path, monkeypatch):
    job = _job(tmp_path, [], playlists=True)
    monkeypatch.setattr(job, "_expand", lambda url: pytest.fail("asked yt-dlp"))
    assert job.expand("https://www.pixiv.net/users/1") == [("https://www.pixiv.net/users/1", False)]


FAKE_VIDEO_GALLERY_DL = """
import os, shutil, sys
args = sys.argv[1:]
folder = os.path.join(args[args.index("-d") + 1], "x", "post")
os.makedirs(folder, exist_ok=True)
path = os.path.join(folder, "clip.mp4")
shutil.copyfile(os.environ["FAKE_VIDEO"], path)
print(path, flush=True)
"""


def test_audio_only_turns_a_video_into_mp3(tmp_path, monkeypatch):
    import shutil
    import subprocess

    ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not (ffmpeg and ffprobe):
        pytest.skip("needs ffmpeg")
    video = tmp_path / "src.mp4"
    subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", "testsrc=size=64x64:rate=10:duration=1",
                    "-f", "lavfi", "-i", "sine=duration=1", "-shortest", str(video)], check=True)
    monkeypatch.setenv("FAKE_VIDEO", str(video))
    lib = tmp_path / "lib"
    _fake_lib(lib, "gallery_dl", "gallery-dl", "1.0", FAKE_VIDEO_GALLERY_DL)
    s = Settings(output_dir=str(tmp_path / "out"), audio_only=True)
    job = Job(Tools(Path("yt-dlp"), Path(ffmpeg), Path(ffprobe), None, {"gallery-dl": lib}), s,
              log=lambda m: None, progress=lambda *a: None)
    monkeypatch.setattr(job, "_run_ytdlp", lambda *a, **k: (_ for _ in ()).throw(
        RuntimeError("ERROR: [twitter] 1: No video could be found in this tweet")))
    files = job.run("https://x.com/a/status/1")
    assert files == [tmp_path / "out" / "x" / "post" / "clip.mp3"]
    assert files[0].stat().st_size > 0
