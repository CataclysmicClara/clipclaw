"""Bilibili links, certificate errors and you-get's missing dukpy.

A Bilibili link copied from the English site (bilibili.com/en/video/...)
went to yt-dlp's generic extractor, which tried to save the web page. On a
computer with antivirus HTTPS scanning, yt-dlp then stopped at "self-signed
certificate in certificate chain". And you-get, the fallback, quit before it
started on every link, because its YouTube module exits when dukpy is
missing.
"""

import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from clipclaw import downloader, extras, router
from clipclaw.downloader import Job, Tools, build_ytdlp_list_command
from clipclaw.settings import Settings

ENGLISH_LINK = (
    "https://www.bilibili.com/en/video/BV12GCjznEoG/?trackid=web_pegasus_0.router-web-pegasus-2479516"
    "-sm4rx.1797588578474.927&spm_id_from=333.1007.tianma.6-2-27.click"
)


@pytest.mark.parametrize("url, expected", [
    (ENGLISH_LINK, "https://www.bilibili.com/video/BV12GCjznEoG/"),
    ("https://www.bilibili.com/video/BV12GCjznEoG?t=21.3", "https://www.bilibili.com/video/BV12GCjznEoG?t=21.3"),
    ("https://www.bilibili.com/video/BV1xx411c7mD?p=2&vd_source=abc&spm_id_from=333.1",
     "https://www.bilibili.com/video/BV1xx411c7mD?p=2"),
    ("https://www.bilibili.com/en/bangumi/play/ep123", "https://www.bilibili.com/bangumi/play/ep123"),
    ("https://www.bilibili.com/festival/x?bvid=BV1xx&spm_id_from=1", "https://www.bilibili.com/festival/x?bvid=BV1xx"),
    ("https://space.bilibili.com/123/favlist?fid=55&spm_id_from=3", "https://space.bilibili.com/123/favlist?fid=55"),
    # Only Bilibili changes, and a path that only starts like /en/ stays.
    ("https://www.youtube.com/watch?v=abc&utm_source=x", "https://www.youtube.com/watch?v=abc&utm_source=x"),
    ("https://www.bilibili.com/en/", "https://www.bilibili.com/en/"),
    ("  https://www.bilibili.com/video/BV1xx  ", "https://www.bilibili.com/video/BV1xx"),
])
def test_bilibili_links_are_tidied(url, expected):
    assert router.tidy_url(url) == expected


def test_yt_dlp_knows_the_tidied_link():
    """yt-dlp's own Bilibili extractor takes the tidied link and not the
    English one. Skipped where yt-dlp isn't installed as a module."""
    bilibili = pytest.importorskip("yt_dlp.extractor.bilibili")
    assert not bilibili.BiliBiliIE.suitable(ENGLISH_LINK)
    assert bilibili.BiliBiliIE.suitable(router.tidy_url(ENGLISH_LINK))


def test_the_job_downloads_the_tidied_link(tmp_path, monkeypatch):
    logs, asked = [], []
    fake = Path(sys.executable)
    job = Job(Tools(fake, fake, fake), Settings(output_dir=str(tmp_path)), log=logs.append,
              progress=lambda *a: None)
    monkeypatch.setattr(job, "_run_ytdlp", lambda url, *a, **k: asked.append(url) or [])
    job.run(ENGLISH_LINK)
    assert asked == ["https://www.bilibili.com/video/BV12GCjznEoG/"]
    assert "Tidied the link to https://www.bilibili.com/video/BV12GCjznEoG/" in logs


# ------------------------------------------------------------ certificates


@pytest.fixture
def fresh_certs():
    downloader._system_certs.clear()
    yield
    downloader._system_certs.clear()


# Fails the way yt-dlp does behind HTTPS scanning, unless it's told to use
# the computer's own certificates.
FAKE_YTDLP = r'''#!{python}
import sys
args = sys.argv[1:]
if "no-certifi" not in args:
    print("ERROR: [BiliBili] 12GCjznEoG: Unable to download webpage: [SSL: CERTIFICATE_VERIFY_FAILED] "
          "certificate verify failed: self-signed certificate in certificate chain (_ssl.c:1087)")
    sys.exit(1)
if "{still_fails}" == "yes":
    print("ERROR: [BiliBili] 12GCjznEoG: [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed")
    sys.exit(1)
paths_file = args[args.index("--print-to-file") + 2]
out_dir = args[args.index("-P") + 1]
dst = out_dir + "/Clip [12GCjznEoG].mp4"
open(dst, "wb").write(b"x")
open(paths_file, "w").write(dst + "\n")
'''


def _cert_job(tmp_path, logs, still_fails="no"):
    fake = tmp_path / "yt-dlp"
    fake.write_text(FAKE_YTDLP.format(python=sys.executable, still_fails=still_fails))
    fake.chmod(0o755)
    py = Path(sys.executable)
    s = Settings(output_dir=str(tmp_path / "out"), convert_1080p50=False, other_downloaders=False)
    return Job(Tools(fake, py, py), s, log=logs.append, progress=lambda *a: None)


@pytest.mark.skipif(os.name == "nt", reason="the fake yt-dlp is a script with a shebang")
def test_a_certificate_error_tries_the_computers_certificates(tmp_path, fresh_certs):
    logs = []
    files = _cert_job(tmp_path, logs).run("https://www.bilibili.com/video/BV12GCjznEoG")
    assert [p.name for p in files] == ["Clip [12GCjznEoG].mp4"]
    assert downloader.CERT_RETRY in logs
    assert downloader.using_system_certs()
    # Every yt-dlp run after that uses them straight away.
    cmd = build_ytdlp_list_command(Tools(Path("yt-dlp"), Path("ffmpeg"), Path("ffprobe")), "u", Settings())
    assert cmd[cmd.index("--compat-options") + 1] == "no-certifi"


@pytest.mark.skipif(os.name == "nt", reason="the fake yt-dlp is a script with a shebang")
def test_a_second_certificate_error_explains_whats_in_the_way(tmp_path, fresh_certs):
    logs = []
    with pytest.raises(RuntimeError, match="CERTIFICATE_VERIFY_FAILED"):
        _cert_job(tmp_path, logs, still_fails="yes").run("https://www.bilibili.com/video/BV12GCjznEoG")
    assert logs.count(downloader.CERT_RETRY) == 1
    assert downloader.CERT_HELP in logs


def test_yt_dlp_uses_certifi_until_a_certificate_error(fresh_certs):
    cmd = build_ytdlp_list_command(Tools(Path("yt-dlp"), Path("ffmpeg"), Path("ffprobe")), "u", Settings())
    assert "--compat-options" not in cmd


# ------------------------------------------------------------------ you-get

# Like you-get: loading its site modules loads the YouTube one, which quits
# with exit code 0 and a note on stderr when dukpy is missing.
FAKE_YOU_GET = """
try:
    import dukpy
except ImportError:
    import sys
    print("you-get: Please install dukpy in order to extract videos from YouTube:", file=sys.stderr)
    sys.exit(0)
print("you-get started")
"""


def test_you_get_runs_without_dukpy(tmp_path):
    lib = tmp_path / "lib"
    pkg = lib / "you_get"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("")
    (pkg / "__main__.py").write_text(textwrap.dedent(FAKE_YOU_GET))
    cmd = extras.run_command("you-get", ["-o", str(tmp_path), "--", "https://www.bilibili.com/video/BV1xx"], lib)
    out = subprocess.run(cmd, cwd=lib, capture_output=True, text=True, timeout=60)
    assert "you-get started" in out.stdout, out.stderr
