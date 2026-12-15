"""Audio language, burned-in subtitles and the language lookup."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from clipclaw import subtitles
from clipclaw.downloader import (
    FORMAT_AUDIO_M4A,
    FORMAT_BEST,
    FORMAT_MP4,
    NVENC,
    Job,
    Section,
    Tools,
    VideoInfo,
    build_burn_command,
    build_ffmpeg_command,
    build_ytdlp_command,
    burned_name,
    converted_name,
    parse_languages,
    subtitle_filter,
    video_filter,
)
from clipclaw.settings import Settings


def _tools():
    return Tools(Path("/b/yt-dlp"), Path("/b/ffmpeg"), Path("/b/ffprobe"), Path("/b/deno"))


def _cmd(tmp_path, subs_dir=None, **kw):
    s = Settings(output_dir=str(tmp_path), **kw)
    return build_ytdlp_command(_tools(), "U", s, tmp_path, tmp_path / "f", subs_dir=subs_dir)


# ------------------------------------------------------------------ audio


def test_audio_format_puts_the_language_first():
    assert subtitles.audio_format(FORMAT_BEST, "es") == (
        "bv*+ba[language^=es]/b[language^=es]/bv*+ba/b"
    )
    assert subtitles.audio_format(FORMAT_MP4, "de").startswith(
        "bv*[ext=mp4]+ba[ext=m4a][language^=de]/b[ext=mp4][language^=de]/bv*+ba[language^=de]/"
    )
    assert subtitles.audio_format(FORMAT_AUDIO_M4A, "ja") == (
        "ba[ext=m4a][language^=ja]/ba[language^=ja]/b[language^=ja]/ba[ext=m4a]/ba/b"
    )
    # Original language, or anything that isn't a language code: unchanged.
    assert subtitles.audio_format(FORMAT_BEST, "") == FORMAT_BEST
    assert subtitles.audio_format(FORMAT_BEST, "es]/b") == FORMAT_BEST


def test_audio_language_in_every_mode(tmp_path):
    for kw in ({}, {"convert_1080p50": False}, {"convert_1080p50": False, "quality": "mp4"},
               {"audio_only": True}):
        cmd = _cmd(tmp_path, audio_lang="fr", **kw)
        assert "[language^=fr]" in cmd[cmd.index("-f") + 1]
        assert "before_dl:%(requested_formats.-1.language,language)s" in cmd
    cmd = _cmd(tmp_path)
    assert "[language" not in " ".join(cmd) and "requested_formats" not in " ".join(cmd)


def test_language_settings_are_checked():
    s = Settings(output_dir="x")
    assert s.audio_lang == "" and s.subs_lang == "en" and not s.burn_subs and s.subs_auto
    assert Settings(output_dir="x", audio_lang="es-419").audio_lang == "es-419"
    assert Settings(output_dir="x", audio_lang="es]+b").audio_lang == ""
    assert Settings(output_dir="x", subs_lang="../x").subs_lang == "en"
    assert Settings(output_dir="x", burn_subs=True).burning
    assert not Settings(output_dir="x", burn_subs=True, audio_only=True).burning


def test_language_names():
    assert subtitles.language_name("es") == "Spanish (es)"
    assert subtitles.language_name("es-419") == "Spanish (es-419)"
    assert subtitles.language_name("xx") == "xx"


# -------------------------------------------------------------- subtitles


def test_subtitle_args_only_when_burning(tmp_path):
    subs = tmp_path / "subs"
    assert "--write-subs" not in _cmd(tmp_path, subs)
    cmd = _cmd(tmp_path, subs, burn_subs=True, subs_lang="es")
    assert cmd[cmd.index("--sub-langs") + 1] == "es(-.*)?"
    assert "--write-auto-subs" in cmd
    assert f"subtitle:{subs}" in cmd
    assert cmd[cmd.index("--convert-subs") + 1] == "srt"
    # The output folder stays the first -P, so the video goes where it did.
    assert cmd[cmd.index("-P") + 1] == str(tmp_path)
    assert "--write-auto-subs" not in _cmd(tmp_path, subs, burn_subs=True, subs_auto=False)
    assert "--write-subs" not in _cmd(tmp_path, subs, burn_subs=True, audio_only=True)


ROLLING = """1
00:00:00,000 --> 00:00:02,000

hola mundo

2
00:00:02,000 --> 00:00:02,010
hola mundo


3
00:00:02,010 --> 00:00:04,000
hola mundo
esto es una

4
00:00:04,000 --> 00:00:04,010
esto es una


5
00:00:04,010 --> 00:00:06,000
esto es una
prueba final
"""


def test_youtube_rolling_captions_show_each_line_once():
    cues = subtitles.parse_srt(ROLLING)
    assert len(cues) == 5 and subtitles.is_rolling(cues)
    text, count = subtitles.prepare(ROLLING)
    assert count == 3
    assert [c.lines for c in subtitles.parse_srt(text)] == [["hola mundo"], ["esto es una"], ["prueba final"]]


def test_normal_subtitles_are_kept_as_they_are():
    srt = (
        "1\r\n00:00:01,000 --> 00:00:03,500\r\nFirst line\r\nsecond line\r\n\r\n"
        "2\r\n00:00:04,000 --> 00:00:05,000\r\n1984\r\n\r\n"
        "3\r\n00:00:06,000 --> 00:00:07,000\r\nsecond line\r\n"
    )
    cues = subtitles.parse_srt(srt)
    assert not subtitles.is_rolling(cues)
    assert [c.lines for c in cues] == [["First line", "second line"], ["1984"], ["second line"]]
    text, count = subtitles.prepare(srt)
    assert count == 3 and "00:00:01,000 --> 00:00:03,500\nFirst line\nsecond line" in text


def test_subtitles_move_to_fit_a_clip():
    text, count = subtitles.prepare(ROLLING, offset=3.0)
    cues = subtitles.parse_srt(text)
    assert count == 2
    assert (cues[0].start, cues[0].end, cues[0].lines) == (0.0, 1.0, ["esto es una"])
    assert (cues[1].start, cues[1].end) == (pytest.approx(1.01), 3.0)


def test_pick_file_prefers_the_exact_language():
    names = ["V [a].es-419.srt", "V [a].es.srt"]
    assert subtitles.pick_file(names, "es") == 1
    assert subtitles.pick_file(names, "es-ES") == 0
    assert subtitles.pick_file([], "es") is None


def test_burn_filter_and_names():
    info = VideoInfo(1080, 1920, 10, True)
    chain = video_filter(info, "rotate", "subs-0.srt").split(",")
    # After rotating and scaling, so the text is upright and full size.
    assert chain.index("subtitles=subs-0.srt") > chain.index("setsar=1")
    assert chain[0] == "transpose=clock"
    cmd = build_ffmpeg_command(Path("ff"), Path("a"), Path("b"), info, "rotate", NVENC, subs="subs-0.srt")
    assert "subtitles=subs-0.srt" in cmd[cmd.index("-vf") + 1]
    with pytest.raises(ValueError):
        subtitle_filter("C:\\x\\subs.srt")
    burn = build_burn_command(Path("ff"), Path("/t/in.webm"), Path("/t/out.mkv"), "subs-1.srt")
    assert burn[burn.index("-vf") + 1] == "subtitles=subs-1.srt,format=yuv420p"
    assert burn[burn.index("-c:a") + 1] == "copy" and "-movflags" not in burn
    assert "-movflags" in build_burn_command(Path("ff"), Path("i.mp4"), Path("o.mp4"), "s.srt")
    assert converted_name(Path("/x/V [a].webm"), "es") == "V [a] [1080p50] [es subs].mp4"
    assert burned_name(Path("/x/V [a].webm"), "es") == "V [a] [es subs].mkv"
    assert burned_name(Path("/x/V [a].mp4"), "en") == "V [a] [en subs].mp4"


# ----------------------------------------------------------------- lookup


def test_parse_languages():
    info = {
        "formats": [
            {"acodec": "none", "vcodec": "avc1", "language": None},
            {"acodec": "opus", "language": "es-419", "format_note": "Spanish (Latin America), medium"},
            {"acodec": "opus", "language": "en", "format_note": "English original (default), medium"},
            {"acodec": "mp4a", "language": "en", "format_note": "English original (default), low"},
            {"acodec": "opus", "language": "bad]code"},
        ],
        "subtitles": {"en": [], "live_chat": []},
        "automatic_captions": {"en-orig": [], "en": [], "fr": []},
    }
    langs = parse_languages(info)
    assert langs.audio == ["en", "es-419"] and langs.original == "en"
    assert langs.subs == ["en"] and langs.auto == ["en", "fr"]
    playlist = parse_languages({"_type": "playlist", "entries": [info]})
    assert playlist.audio == ["en", "es-419"]
    assert parse_languages({}).audio == [] and parse_languages(None).subs == []


# ------------------------------------------------------------- end to end

FAKE_YTDLP = r'''#!{python}
import subprocess, sys
args = sys.argv[1:]
out_dir = args[args.index("-P") + 1]
subs_dir = next(a.split(":", 1)[1] for a in args if a.startswith("subtitle:"))
paths_file = args[args.index("--print-to-file") + 2]
dst = out_dir + "/Test clip [abc123].webm"
subprocess.run(["{ffmpeg}", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=25",
                "-t", "2", "-c:v", "libvpx", "-b:v", "200k", dst], check=True)
import os
os.makedirs(subs_dir, exist_ok=True)
open(subs_dir + "/Test clip [abc123].es.srt", "w").write("1\n00:00:00,000 --> 00:00:02,000\nhola\n")
open(paths_file, "w").write(dst + "\n")
'''


@pytest.mark.skipif(os.name == "nt", reason="the fake yt-dlp is a script with a shebang")
def test_burn_without_converting(tmp_path):
    ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not (ffmpeg and ffprobe):
        pytest.skip("needs ffmpeg and ffprobe on PATH")
    filters = subprocess.run([ffmpeg, "-hide_banner", "-filters"], capture_output=True, text=True).stdout
    if " subtitles " not in filters or "libvpx" not in subprocess.run(
        [ffmpeg, "-hide_banner", "-encoders"], capture_output=True, text=True
    ).stdout:
        pytest.skip("needs ffmpeg with libass and libvpx")
    fake = tmp_path / "yt-dlp"
    fake.write_text(FAKE_YTDLP.format(python=sys.executable, ffmpeg=ffmpeg))
    fake.chmod(0o755)
    out = tmp_path / "out"
    logs = []
    job = Job(
        Tools(fake, Path(ffmpeg), Path(ffprobe)),
        Settings(output_dir=str(out), convert_1080p50=False, burn_subs=True, subs_lang="es", gpu_encode=False),
        log=logs.append,
        progress=lambda *a: None,
    )
    files = job.run("https://example.com/v")
    assert [p.name for p in files] == ["Test clip [abc123] [es subs].mkv"]
    # Only the finished file: no temp folder, no subtitle files.
    assert [p.name for p in out.iterdir()] == ["Test clip [abc123] [es subs].mkv"]
    assert any("Burning in Spanish (es) subtitles" in m for m in logs)
    codec = subprocess.run(
        [ffprobe, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_name",
         "-of", "csv=p=0", str(files[0])], capture_output=True, text=True,
    ).stdout.strip()
    assert codec == "h264"


def test_section_offset_reaches_the_subtitles(tmp_path):
    """A clip's subtitles are moved by the clip's start."""
    job = Job(_tools(), Settings(output_dir=str(tmp_path), burn_subs=True, subs_lang="es"),
              log=lambda m: None, progress=lambda *a: None, section=Section(3.0, None))
    subs_dir = tmp_path / "subs"
    subs_dir.mkdir()
    (subs_dir / "V [a] [0m03s-end].es.srt").write_text(ROLLING, encoding="utf-8")
    name = job._prepare_subs(tmp_path / "V [a] [0m03s-end].mkv", subs_dir, tmp_path, 0)
    assert name == "subs-0.srt"
    cues = subtitles.parse_srt((tmp_path / name).read_text(encoding="utf-8"))
    assert cues[0].lines == ["esto es una"] and cues[0].start == 0.0


def test_missing_subtitles_are_logged(tmp_path):
    logs = []
    job = Job(_tools(), Settings(output_dir=str(tmp_path), burn_subs=True, subs_lang="ko"),
              log=logs.append, progress=lambda *a: None)
    assert job._prepare_subs(tmp_path / "V.mkv", tmp_path / "nope", tmp_path, 0) is None
    assert logs == ["No Korean (ko) subtitles for this video, so it's saved without them."]
