"""Audio only, sections, cookies, playlists, GPU conversion and the
archive mode of clipclaw-decrypt."""

import datetime
import json
import sys
from pathlib import Path

import pytest

from clipclaw import downloader, reportcrypto, reportkeys, settings as settings_mod
from clipclaw.downloader import (
    FORMAT_AUDIO,
    FORMAT_AUDIO_M4A,
    NVENC,
    QSV,
    X264,
    Job,
    Section,
    Tools,
    VideoInfo,
    build_ffmpeg_command,
    build_ytdlp_command,
    build_ytdlp_list_command,
    listed_encoders,
    parse_section,
    parse_time,
)
from clipclaw.settings import Settings


def _tools():
    return Tools(Path("/b/yt-dlp"), Path("/b/ffmpeg"), Path("/b/ffprobe"), Path("/b/deno"))


def _cmd(tmp_path, section=None, whole=False, **kw):
    s = Settings(output_dir=str(tmp_path), **kw)
    return build_ytdlp_command(_tools(), "U", s, tmp_path, tmp_path / "f", section, whole)


# ---------------------------------------------------------------- settings


def test_new_settings_default_and_validate():
    s = Settings(output_dir="x")
    assert s.gpu_encode and not s.audio_only and not s.playlists
    assert s.audio_format == "mp3" and s.cookies_browser == ""
    assert Settings(output_dir="x", audio_format="flac").audio_format == "mp3"
    assert Settings(output_dir="x", cookies_browser="netscape").cookies_browser == ""
    assert Settings(output_dir="x", cookies_browser="firefox").cookies_browser == "firefox"


def test_audio_only_turns_conversion_off():
    assert Settings(output_dir="x").converting
    assert not Settings(output_dir="x", audio_only=True).converting
    assert not Settings(output_dir="x", convert_1080p50=False).converting


def test_old_settings_file_still_loads(tmp_path, monkeypatch):
    monkeypatch.setenv("CLIPCLAW_CONFIG_DIR", str(tmp_path))
    path = settings_mod._file()
    assert tmp_path in path.parents
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"output_dir": "D", "convert_1080p50": False, "gone": 1}), encoding="utf-8")
    s = settings_mod.load()
    assert s.output_dir == "D" and not s.convert_1080p50 and s.gpu_encode


# ---------------------------------------------------------------- sections


@pytest.mark.parametrize(
    "text,seconds",
    [("90", 90), ("1:30", 90), ("01:02:03", 3723), ("1:30.5", 90.5), (" 0 ", 0), ("", None)],
)
def test_parse_time(text, seconds):
    assert parse_time(text) == seconds


@pytest.mark.parametrize("text", ["1:75", "abc", "1:2:3:4", "-5", "1.5:00", "1::2"])
def test_parse_time_rejects(text):
    with pytest.raises(ValueError):
        parse_time(text)


def test_parse_section():
    assert parse_section("", "") is None
    assert parse_section("", "1:00") == Section(0, 60)
    assert parse_section("1:00", "") == Section(60, None)
    with pytest.raises(ValueError, match="after the start"):
        parse_section("2:00", "1:00")


def test_section_args_and_labels():
    assert Section(60, 150).ytdlp_arg() == "*60-150"
    assert Section(90.5, None).ytdlp_arg() == "*90.5-inf"
    assert Section(60, 150).label() == "1m00s-2m30s"
    assert Section(3723, None).label() == "1h02m03s-end"
    assert Section(5.25, 10).label() == "0m05.25s-0m10s"
    assert ":" not in Section(3723, 4000).label()


def test_section_in_command(tmp_path):
    cmd = _cmd(tmp_path, Section(60, 150))
    i = cmd.index("--download-sections")
    assert cmd[i + 1] == "*60-150" and "--force-keyframes-at-cuts" in cmd
    assert cmd[cmd.index("-o") + 1] == "%(title).150B [%(id)s] [1m00s-2m30s].%(ext)s"
    assert "--download-sections" not in _cmd(tmp_path)
    best = _cmd(tmp_path, Section(0, 10), convert_1080p50=False)
    assert best[best.index("--merge-output-format") + 1] == "mkv"
    assert "--merge-output-format" not in _cmd(tmp_path, convert_1080p50=False)


# ---------------------------------------------------- audio, cookies, lists


def test_audio_only_commands(tmp_path):
    mp3 = _cmd(tmp_path, audio_only=True)
    assert mp3[mp3.index("-f") + 1] == FORMAT_AUDIO
    assert ["-x", "--audio-format", "mp3"] == mp3[mp3.index("-x"):mp3.index("-x") + 3]
    assert "--embed-metadata" in mp3 and "-S" not in mp3
    m4a = _cmd(tmp_path, audio_only=True, audio_format="m4a")
    assert m4a[m4a.index("-f") + 1] == FORMAT_AUDIO_M4A and "m4a" in m4a
    assert m4a[-2:] == ["--", "U"]


def test_cookies(tmp_path):
    assert "--cookies-from-browser" not in _cmd(tmp_path)
    cmd = _cmd(tmp_path, cookies_browser="firefox")
    assert cmd[cmd.index("--cookies-from-browser") + 1] == "firefox"
    lister = build_ytdlp_list_command(_tools(), "U", Settings(output_dir="x", cookies_browser="edge"))
    assert "edge" in lister


def test_playlist_flags(tmp_path):
    assert "--no-playlist" in _cmd(tmp_path) and "--yes-playlist" not in _cmd(tmp_path)
    whole = _cmd(tmp_path, whole=True)
    assert "--yes-playlist" in whole and "--no-playlist" not in whole
    lister = build_ytdlp_list_command(_tools(), "U", Settings(output_dir="x"))
    assert "--flat-playlist" in lister and "--yes-playlist" in lister
    assert lister[-2:] == ["--", "U"]


def _fake_lister(monkeypatch, lines, code=0):
    script = "import sys\n" + "".join(f"print({line!r})\n" for line in lines) + f"sys.exit({code})\n"
    monkeypatch.setattr(
        downloader, "build_ytdlp_list_command", lambda *a: [sys.executable, "-c", script]
    )


def _job(tmp_path, logs=None):
    fake = Path(sys.executable)
    return Job(
        Tools(fake, fake, fake),
        Settings(output_dir=str(tmp_path), playlists=True),
        log=(logs.append if logs is not None else lambda m: None),
        progress=lambda *a: None,
    )


def test_expand_splits_playlists(tmp_path, monkeypatch):
    _fake_lister(monkeypatch, [
        "WARNING: something minor",
        "CLIPCLAW_ENTRY https://example.com/v/1",
        "CLIPCLAW_ENTRY https://example.com/v/2",
    ])
    logs = []
    assert _job(tmp_path, logs).expand("P") == [
        ("https://example.com/v/1", False), ("https://example.com/v/2", False)
    ]
    assert "WARNING: something minor" in logs


def test_expand_single_video_keeps_link(tmp_path, monkeypatch):
    _fake_lister(monkeypatch, ["CLIPCLAW_ENTRY https://example.com/watch?v=1"])
    assert _job(tmp_path).expand("ORIGINAL") == [("ORIGINAL", False)]


def test_expand_falls_back_to_whole_playlist(tmp_path, monkeypatch):
    _fake_lister(monkeypatch, ["CLIPCLAW_ENTRY https://example.com/v/1", "CLIPCLAW_ENTRY NA"])
    assert _job(tmp_path).expand("P") == [("P", True)]


def test_expand_failure_raises_last_error(tmp_path, monkeypatch):
    _fake_lister(monkeypatch, ["ERROR: Unsupported URL: x"], code=1)
    with pytest.raises(RuntimeError, match="Unsupported URL"):
        _job(tmp_path).expand("P")


# ------------------------------------------------------------------- GPU


ENCODERS_OUTPUT = """Encoders:
 V..... = Video
 ------
 V....D libx264              libx264 H.264 / AVC / MPEG-4 AVC (codec h264)
 V....D h264_nvenc           NVIDIA NVENC H.264 encoder (codec h264)
 V....D h264_qsv             H.264 / AVC (Intel Quick Sync Video acceleration) (codec h264)
 A....D aac                  AAC (Advanced Audio Coding)
"""


def test_listed_encoders():
    names = listed_encoders(ENCODERS_OUTPUT)
    assert {"libx264", "h264_nvenc", "h264_qsv", "aac"} <= names
    assert "=" not in names and "Video" not in names


@pytest.fixture
def fresh_cache(monkeypatch):
    monkeypatch.setattr(downloader, "_encoder_cache", {})
    monkeypatch.setattr(downloader.paths, "system", lambda: "windows")
    monkeypatch.setattr(downloader, "_encoders_output", lambda f: ENCODERS_OUTPUT)


def test_pick_encoder_takes_first_that_works(fresh_cache, monkeypatch):
    tried = []

    def test(ffmpeg, enc):
        tried.append(enc.name)
        return enc is QSV  # NVENC is listed but this PC has no NVIDIA card

    monkeypatch.setattr(downloader, "_test_encoder", test)
    logs = []
    assert downloader.pick_encoder(Path("/f"), True, logs.append) is QSV
    assert tried == ["h264_nvenc", "h264_qsv"]  # AMF isn't listed, so not tried
    assert "Intel Quick Sync" in logs[0]
    # Cached for the session: no second round of tests.
    assert downloader.pick_encoder(Path("/f"), True) is QSV and len(tried) == 2
    downloader.forget_encoder(Path("/f"))
    assert downloader.pick_encoder(Path("/f"), True) is X264


def test_pick_encoder_off_or_nothing_works(fresh_cache, monkeypatch):
    monkeypatch.setattr(downloader, "_test_encoder", lambda f, e: False)
    assert downloader.pick_encoder(Path("/f"), False) is X264
    assert downloader.pick_encoder(Path("/f"), True) is X264


def test_ffmpeg_command_uses_encoder(tmp_path):
    info = VideoInfo(1280, 720, 10, True)
    default = build_ffmpeg_command(Path("ff"), Path("a"), Path("b"), info, "rotate")
    assert "libx264" in default and "-crf" in default
    gpu = build_ffmpeg_command(Path("ff"), Path("a"), Path("b"), info, "rotate", NVENC)
    assert "h264_nvenc" in gpu and "libx264" not in gpu and "-crf" not in gpu
    assert gpu[gpu.index("-g") + 1] == "100" and gpu[-1] == "b"


def test_gpu_failure_falls_back_to_x264(tmp_path, monkeypatch):
    monkeypatch.setattr(downloader, "_encoder_cache", {})
    monkeypatch.setattr(downloader, "probe", lambda f, p: VideoInfo(1280, 720, 2, False))
    monkeypatch.setattr(downloader, "pick_encoder", lambda f, gpu, log=None: NVENC)
    used = []

    def fake_build(ffmpeg, src, dst, info, mode, encoder=X264):
        used.append(encoder.name)
        if encoder is NVENC:
            script = "import sys; print('No NVENC capable devices found'); sys.exit(1)"
        else:
            script = f"open({str(dst)!r}, 'w').write('ok'); print('out_time_us=2000000')"
        return [sys.executable, "-c", script]

    monkeypatch.setattr(downloader, "build_ffmpeg_command", fake_build)
    logs = []
    job = _job(tmp_path, logs)
    dst = tmp_path / "out.mp4"
    job._convert(tmp_path / "in.mkv", dst)
    assert used == ["h264_nvenc", "libx264"]
    assert dst.read_text() == "ok"
    assert any("Trying again with x264" in m and "No NVENC" in m for m in logs)
    assert downloader._encoder_cache[str(job.tools.ffmpeg)] is X264


# --------------------------------------------------------- decrypt --json


@pytest.fixture
def keypair():
    return reportcrypto.generate_keypair()


def _line(msg_id, when, message, **extra):
    rec = {"saved": "2026-12-14T01:44:21Z", "ntfy": {
        "id": msg_id, "time": when, "event": "message", "title": "ClipClaw bug report", "message": message,
    }}
    rec.update(extra)
    return json.dumps(rec) + "\n"


def test_decrypt_archive_folder(tmp_path, keypair, capsys, monkeypatch):
    priv, pub = keypair
    keyfile = tmp_path / "k.key"
    keyfile.write_text(priv + "\n", encoding="utf-8")
    archive = tmp_path / "archive"
    (archive / "attachments" / "2026-12").mkdir(parents=True)
    big = "Name: Sam\n" + reportcrypto.encrypt("from the attachment", pub)
    (archive / "attachments" / "2026-12" / "b-attachment.txt").write_text(big, encoding="utf-8")
    (archive / "messages-2026-11.jsonl").write_text(
        _line("a", 1796083200, "Name: Clara\n" + reportcrypto.encrypt("first report", pub)),
        encoding="utf-8",
    )
    (archive / "messages-2026-12.jsonl").write_text(
        _line("a", 1796083200, "duplicate")  # same ntfy ID: shown once
        + _line("b", 1797173412, "You received a file: attachment.txt",
                attachment_file="attachments/2026-12/b-attachment.txt")
        + "not json\n"
        + _line("c", 1797173500, "logger test")
        + _line("d", 1797173600, "x", attachment_error="HTTP 404")
        + _line("e", 1797173700, "x", attachment_file="../../k.key"),
        encoding="utf-8",
    )
    reportkeys.decrypt_main(["--json", str(archive), "--key", str(keyfile)])
    out = capsys.readouterr().out
    assert out.index("first report") < out.index("from the attachment")  # oldest file first
    assert out.count("first report") == 1 and "duplicate" not in out
    # Send times show in the local time zone.
    stamp = datetime.datetime.fromtimestamp(1796083200).strftime("%Y-%m-%d %H:%M")
    assert f"===== {stamp}  ClipClaw bug report =====" in out
    assert "Name: Sam" in out
    assert "messages-2026-12.jsonl line 3: not a saved ntfy message" in out
    assert "logger test\n[this report was not encrypted]" in out
    assert "couldn't save the attachment: HTTP 404" in out
    assert "outside the archive folder" in out and priv not in out


def test_decrypt_archive_single_file(tmp_path, keypair, capsys):
    priv, pub = keypair
    keyfile = tmp_path / "k.key"
    keyfile.write_text(priv, encoding="utf-8")
    f = tmp_path / "messages-2026-12.jsonl"
    f.write_text(_line("a", 1797173412, reportcrypto.encrypt("hello \x1b[2J there", pub)), encoding="utf-8")
    reportkeys.decrypt_main(["--json", str(f), "--key", str(keyfile)])
    out = capsys.readouterr().out
    assert "hello ?[2J there" in out  # escape codes are defused


def test_decrypt_options_are_exclusive(tmp_path):
    with pytest.raises(SystemExit):
        reportkeys.decrypt_main(["--json", str(tmp_path), "--paste"])


# ------------------------------------------------------ ffmpeg progress


def test_ffmpeg_progress_lines():
    from clipclaw.downloader import FfmpegProgress

    p = FfmpegProgress()
    assert not p.feed("[download] Destination: x.mkv")
    assert p.feed("frame=120") and p.feed("progress=continue") and p.feed("speed=N/A")
    assert p.speed is None
    assert p.feed("speed= 5.3x") and p.speed == 5.3
    assert p.feed("out_time_us=30000000") and p.feed("speed=0.5x")
    assert p.seconds == 30 and p.speed == 0.5
    assert p.status("Cutting the clip", 300) == ("Cutting the clip  ETA 9:00", 10.0)
    assert p.status("Cutting the clip", None) == ("Cutting the clip  0:30 done", None)
    p.feed("out_time_us=4000000000")
    assert p.status("x", 3600)[1] == 100.0


def test_section_command_asks_for_progress_and_duration(tmp_path):
    cmd = _cmd(tmp_path, Section(0, 300))
    assert "-progress pipe:1" in cmd[cmd.index("--downloader-args") + 1]
    i = cmd.index("before_dl:%(duration)s")
    assert cmd[i - 1] == "--print-to-file" and cmd[i + 1] == str(tmp_path / "duration.txt")
    assert "before_dl:%(duration)s" not in _cmd(tmp_path)


@pytest.mark.parametrize("section,duration,expected", [
    (Section(0, 300), "1000", [10.0, 50.0]),  # 30 s and 150 s of a 300 s clip
    (Section(100, None), "400", [10.0, 50.0]),  # runs to the end: 300 s long
    (Section(100, None), "NA", [None, None]),  # length unknown
])
def test_clip_download_reports_progress(tmp_path, monkeypatch, section, duration, expected):
    out = tmp_path / "clip.mkv"

    def fake_build(tools, url, settings, dest, paths_file, section=None, whole=False, encoder=None, subs_dir=None):
        script = (
            f"open({str(downloader.duration_file(paths_file))!r}, 'w').write({duration!r} + '\\n')\n"
            "print('[download] Destination: clip.mkv', flush=True)\n"
            "for t in (30, 150):\n"
            "    print(f'out_time_us={t * 1000000}\\nspeed=2.0x\\nprogress=continue', flush=True)\n"
            f"open({str(paths_file)!r}, 'w').write({str(out)!r})\n"
        )
        return [sys.executable, "-c", script]

    monkeypatch.setattr(downloader, "build_ytdlp_command", fake_build)
    monkeypatch.setattr(downloader, "pick_encoder", lambda *a, **k: X264)
    logs, progress = [], []
    fake = Path(sys.executable)
    job = Job(Tools(fake, fake, fake), Settings(output_dir=str(tmp_path), convert_1080p50=False),
              log=logs.append, progress=lambda label, pct: progress.append((label, pct)), section=section)
    (tmp_path / "work").mkdir()
    assert job._download("U", tmp_path, tmp_path / "work" / "files.txt") == [out]
    assert [pct for _, pct in progress] == expected
    assert progress[0][0].startswith("Cutting the clip")
    if expected[0] is None:
        assert progress[0][0] == "Cutting the clip  0:30 done"
    assert sum("Cutting the clip" in m for m in logs) == 1
    assert not any("out_time" in m or "speed=" in m for m in logs)


# ------------------------------------------------------ plain-English log


CLARA_LOG = r"""[youtube] Extracting URL: https://www.youtube.com/watch?v=5LQXbOAsNxE
[youtube] 5LQXbOAsNxE: Downloading webpage
[youtube] 5LQXbOAsNxE: Downloading tv samsung client config
[youtube] 5LQXbOAsNxE: Downloading player b6fad11a-tcl
[youtube] 5LQXbOAsNxE: Downloading tv samsung player API JSON
[youtube] 5LQXbOAsNxE: Downloading visionos player API JSON
[youtube] [jsc:deno] Solving JS challenges using deno
[youtube] 5LQXbOAsNxE: Downloading m3u8 information
[info] 5LQXbOAsNxE: Downloading 1 format(s): 400+251
[info] 5LQXbOAsNxE: Downloading 1 time ranges: 0.0-300.0
[download] Sleeping 4.00 seconds as required by the site...
[download] Destination: C:\Users\me\Downloads\Big Update! [5LQXbOAsNxE] [0m00s-5m00s].mkv"""


def test_friendly_log_for_a_youtube_clip():
    from clipclaw.friendly import describe

    got = [describe(line) for line in CLARA_LOG.splitlines()]
    assert got == [
        "Looking up the link on YouTube.",
        "Reading the video's page on YouTube.",
        "Getting YouTube's settings for its Samsung TV app.",
        "Downloading YouTube's player code (version b6fad11a-tcl). yt-dlp needs it to unlock the video.",
        "Asking YouTube which formats it offers, posing as its Samsung TV app.",
        "Asking YouTube which formats it offers, posing as its Apple Vision Pro app.",
        "Solving YouTube's download check with deno. YouTube scrambles its video links until this is done.",
        "Getting the list of video qualities.",
        "Picked the best video and audio streams (formats 400+251).",
        "Downloading only 0:00 to 5:00.",
        "Waiting 4 seconds, because the site asks downloaders to slow down.",
        "Saving to Big Update! [5LQXbOAsNxE] [0m00s-5m00s].mkv",
    ]


def test_friendly_log_leaves_other_lines_alone():
    from clipclaw.friendly import describe

    for line in ("WARNING: [youtube] Extracting URL: x", "ERROR: [youtube] x: Video unavailable",
                 "Saved /home/me/clip.mp4", "Converting to 1080p50 (1280x720 landscape)", ""):
        assert describe(line) is None
    assert describe("[download] 30.0-inf") is None
    assert describe("[info] x: Downloading 1 time ranges: 30.0-inf") == "Downloading only 0:30 to the end."
    assert describe("[generic] Extracting URL: http://x/y.mp4") == "Looking up the link on the web page."
    assert describe("[youtube] x: Downloading weird new player API JSON").endswith("weird new app.")
    assert describe("Extracted 12 cookies from firefox") == "Read 12 cookies from Firefox."
    assert describe('[Merger] Merging formats into "/tmp/a b [x].mkv"') == "Joining the video and audio into a b [x].mkv"


# ------------------------------------------------------ ClipClaw updates


def test_self_update_status(monkeypatch):
    from clipclaw import selfupdate

    monkeypatch.delenv("CLIPCLAW_NO_SELF_UPDATE", raising=False)
    monkeypatch.setattr(selfupdate, "fetch_latest", lambda: ("999.0", "https://x/c.whl"))
    assert selfupdate.status() == ("newer", "999.0", "https://x/c.whl")
    monkeypatch.setattr(selfupdate, "fetch_latest", lambda: ("0.0.1", "https://x/c.whl"))
    assert selfupdate.status()[0] == "current" and selfupdate.check() is None

    def boom():
        raise OSError("offline")

    monkeypatch.setattr(selfupdate, "fetch_latest", boom)
    assert selfupdate.status() == ("error", None, None)
    monkeypatch.setenv("CLIPCLAW_NO_SELF_UPDATE", "1")
    assert selfupdate.status() == ("off", None, None)


def test_cut_encoder_args(tmp_path):
    cmd = _cmd(tmp_path, Section(0, 60))
    plain = cmd[cmd.index("--downloader-args") + 1]
    gpu = build_ytdlp_command(_tools(), "U", Settings(output_dir=str(tmp_path)), tmp_path, tmp_path / "f",
                              Section(0, 60), False, NVENC)
    args = gpu[gpu.index("--downloader-args") + 1]
    assert args.startswith(plain) and "-c:v h264_nvenc" in args and args.endswith("-pix_fmt yuv420p")
    # Only for cuts: a normal download that happens to use ffmpeg keeps -c copy.
    whole = build_ytdlp_command(_tools(), "U", Settings(output_dir=str(tmp_path)), tmp_path, tmp_path / "f",
                                None, False, NVENC)
    assert "nvenc" not in " ".join(whole)


def test_gpu_cut_failure_retries_on_cpu(tmp_path, monkeypatch):
    monkeypatch.setattr(downloader, "_encoder_cache", {})
    monkeypatch.setattr(downloader, "pick_encoder", lambda f, gpu, log=None: NVENC if gpu else X264)
    out = tmp_path / "clip.mkv"
    used = []

    def fake_build(tools, url, settings, dest, paths_file, section=None, whole=False, encoder=None, subs_dir=None):
        used.append(encoder.name if encoder else None)
        if encoder:
            script = "import sys; print('ERROR: ffmpeg exited with code 187'); sys.exit(1)"
        else:
            script = (
                "print('out_time_us=1000000\\nprogress=continue', flush=True)\n"
                f"open({str(paths_file)!r}, 'w').write({str(out)!r})\n"
            )
        return [sys.executable, "-c", script]

    monkeypatch.setattr(downloader, "build_ytdlp_command", fake_build)
    logs = []
    fake = Path(sys.executable)
    job = Job(Tools(fake, fake, fake), Settings(output_dir=str(tmp_path), convert_1080p50=False),
              log=logs.append, progress=lambda *a: None, section=Section(0, 10))
    (tmp_path / "w").mkdir()
    assert job._download("U", tmp_path, tmp_path / "w" / "files.txt") == [out]
    assert used == ["h264_nvenc", None]
    assert any("Trying again with x264 on the CPU" in m for m in logs)
    assert any("Cutting the clip on the CPU" in m for m in logs)
    assert downloader._encoder_cache[str(fake)] is X264

    # GPU option off, or audio only: no hardware encoder is even looked for.
    used.clear()
    job.settings.gpu_encode = False
    job._download("U", tmp_path, tmp_path / "w" / "files.txt")
    job.settings.gpu_encode, job.settings.audio_only = True, True
    job._download("U", tmp_path, tmp_path / "w" / "files.txt")
    assert used == [None, None]
