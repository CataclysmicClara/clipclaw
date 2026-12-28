"""TsCleaner: the "Ad Removed" screen over the pictures of a Twitch-style
ad break that reach the recording without their own settings (see
tsclean)."""

import shutil
import subprocess
from pathlib import Path

import pytest

from clipclaw import tsclean
from clipclaw.downloader import build_segment_command
from clipclaw.tsclean import TsCleaner, clean_file

needs_ffmpeg = pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="needs ffmpeg"
)


def _encode(path, source, seconds, *video):
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y",
         "-f", "lavfi", "-i", f"{source}=size=160x90:rate=25",
         "-f", "lavfi", "-i", "sine=sample_rate=48000",
         "-t", str(seconds), "-c:v", "libx264", "-pix_fmt", "yuv420p", *video,
         "-c:a", "aac", "-f", "mpegts", str(path)],
        check=True,
    )


CONTENT = ["-preset", "veryfast", "-refs", "8", "-g", "25", "-sc_threshold", "0"]


def _make_ad_break(folder: Path) -> Path:
    """4 seconds of stream, a 3-second ad, 4 more seconds of stream, joined
    the way yt-dlp's ffmpeg joins Twitch's: the ad comes from another
    encoder and has lost its SPS and PPS, so the MPEG-TS muxer puts the
    stream's own in front of each ad keyframe."""
    _encode(folder / "c1.ts", "testsrc", 4, *CONTENT)
    _encode(folder / "c2.ts", "testsrc2", 4, *CONTENT)
    _encode(folder / "ad.ts", "smptebars", 3, "-preset", "ultrafast", "-g", "25",
            "-bsf:v", "filter_units=remove_types=7|8")
    (folder / "list.txt").write_text("file c1.ts\nfile ad.ts\nfile c2.ts\n")
    mixed = folder / "mixed.ts"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(folder / "list.txt"),
         "-map", "0", "-c", "copy", "-f", "mpegts", str(mixed)],
        check=True, capture_output=True,
    )
    return mixed


def _decode_errors(path: Path) -> int:
    err = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    return len([line for line in err.splitlines() if line.strip()])


def _times(path: Path, stream: str):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", stream,
         "-show_entries", "packet=pts_time,duration_time", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout
    return sorted(tuple(float(x) for x in line.split(",")[:2]) for line in out.split() if line)


def _levels(path: Path):
    """The brightness of each picture, 0 to 255."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-fps_mode", "passthrough",
                          "-vf", "scale=16:9", "-pix_fmt", "gray", "-f", "rawvideo", "-"],
                         capture_output=True, check=True).stdout
    return [sum(raw[k:k + 144]) / 144 for k in range(0, len(raw), 144)]


@pytest.fixture
def said(monkeypatch):
    """What each "Ad Removed" screen says."""
    screens = []

    class Card(tsclean.AdCard):
        def __init__(self, *args):
            screens.append(args[4])
            super().__init__(*args)

    monkeypatch.setattr(tsclean, "AdCard", Card)
    return screens


def _clean(src: Path, dst: Path, chunk: int, **options):
    logs = []
    cleaner = TsCleaner(logs.append, **options)
    with open(src, "rb") as fin, open(dst, "wb") as fout:
        while True:
            data = fin.read(chunk)
            if not data:
                break
            fout.write(cleaner.feed(data))
        fout.write(cleaner.flush())
    return cleaner, logs


@needs_ffmpeg
@pytest.mark.parametrize("chunk", [1000, 1 << 16])
def test_a_screen_takes_the_place_of_the_ad_break(tmp_path, chunk, said):
    mixed = _make_ad_break(tmp_path)
    assert _decode_errors(mixed) > 0  # the fixture shows the bug
    out = tmp_path / "out.ts"
    cleaner, logs = _clean(mixed, out, chunk)

    assert _decode_errors(out) == 0
    assert logs == ["Put an \"Ad Removed\" screen over pictures that can't be shown, from 0:04 to 0:07 "
                    "in the recording. On Twitch that's an ad break."]
    assert said == [["Ad Removed", "Stream resumes at 0:07"]]
    # Every picture of the stream is at the time it had.
    v, was = _times(out, "v"), _times(mixed, "v")
    c1, c2 = len(_times(tmp_path / "c1.ts", "v")), len(_times(tmp_path / "c2.ts", "v"))
    assert v[:c1] == was[:c1] and v[-c2:] == was[-c2:]
    # The screen fills the time between them, at the stream's frame rate.
    screen = [p for p, _ in v[c1:-c2]]
    assert abs(len(screen) - 75) <= 1 and abs(screen[0] - v[c1 - 1][0] - 0.04) < 0.001
    steps = [b - a for a, b in zip(screen, screen[1:] + [v[-c2][0]])]
    assert all(0.0399 < s < 0.041 for s in steps), steps
    levels = _levels(out)
    assert len(levels) == len(v)
    assert all(level < 40 for level in levels[c1:-c2])
    assert min(levels[:c1] + levels[-c2:]) > 60
    # The sound runs on through it, with no gap longer than one AAC frame.
    a = _times(out, "a")
    assert all(-0.001 < q - (p + d) < 1024 / 48000 for (p, d), (q, _) in zip(a, a[1:]))
    assert a[0] == _times(mixed, "a")[0] and a[-1] == _times(mixed, "a")[-1]
    # And it's silent while the screen shows.
    sound = subprocess.run(["ffmpeg", "-v", "error", "-i", str(out), "-map", "0:a", "-ac", "1",
                            "-f", "s16le", "-"], capture_output=True, check=True).stdout
    middle = [int((t - a[0][0]) * 48000) * 2 for t in (screen[0] + 0.3, screen[-1] - 0.1)]
    assert not any(sound[middle[0]:middle[1]])
    assert any(sound[:middle[0]]) and any(sound[middle[1] + 48000:])


@needs_ffmpeg
def test_a_recording_that_ends_in_an_ad_break(tmp_path, said):
    """There's no time to jump to, but the recording is as long as it was."""
    mixed = _make_ad_break(tmp_path)
    (tmp_path / "list.txt").write_text("file c1.ts\nfile ad.ts\n")
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(tmp_path / "list.txt"),
         "-map", "0", "-c", "copy", "-f", "mpegts", str(mixed)],
        check=True, capture_output=True,
    )
    out = tmp_path / "out.ts"
    _clean(mixed, out, 1 << 16)
    assert said == [["Ad Removed"]]
    assert _decode_errors(out) == 0
    assert abs(_times(out, "v")[-1][0] - _times(mixed, "v")[-1][0]) < 0.001


@needs_ffmpeg
def test_a_very_long_ad_break_isnt_held_back(tmp_path, monkeypatch, said):
    """In case it isn't one: the screen is given back as it goes."""
    monkeypatch.setattr(tsclean, "MAX_WAIT", 1.5 * tsclean.CLOCK)
    mixed = _make_ad_break(tmp_path)
    out = tmp_path / "out.ts"
    _clean(mixed, out, 1 << 16)
    assert said == [["Ad Removed"], ["Ad Removed", "Stream resumes at 0:07"]]
    assert _decode_errors(out) == 0
    assert len(_times(out, "v")) in range(len(_times(mixed, "v")), len(_times(mixed, "v")) + 3)


@needs_ffmpeg
@pytest.mark.parametrize("seconds,block", [(2, 4), (3, 3), (4, 2), (5, 2), (9, 1)])
def test_the_screen_says_which_block_the_stream_resumes_in(tmp_path, said, seconds, block):
    out = tmp_path / "out.ts"
    _clean(_make_ad_break(tmp_path), out, 1 << 16, block_seconds=seconds)
    subprocess.run(build_segment_command(Path(shutil.which("ffmpeg")), str(out), tmp_path / "x", ".ts", seconds),
                   check=True, capture_output=True)
    blocks = sorted(tmp_path.glob("x *.ts"))
    times = {b: [t for t, _ in _times(b, "v")] for b in blocks}
    dark = [(b, t) for b in blocks for t, level in zip(times[b], _levels(b)) if level < 40]
    # The stream resumes with the picture after the last dark one.
    name, last = dark[-1]
    resumes = last + 0.04 - times[name][0]
    assert name.name == f"x {block:03d}.ts"
    if block == 1:
        assert said == [["Ad Removed", "Stream resumes at 0:07"]]
    else:
        assert said == [["Ad Removed", f"Stream resumes at 0:{int(resumes):02d} in block {block:03d}",
                         "0:07 in the whole recording"]]


@needs_ffmpeg
def test_times_carry_on_when_the_streams_clock_starts_again(tmp_path, said):
    """MPEG-TS times go back to 0 every 26.5 hours."""
    mixed = _make_ad_break(tmp_path)
    data = bytearray(mixed.read_bytes())
    shifter = TsCleaner()
    for at in range(0, len(data), 188):
        p = data[at:at + 188]
        shifter._shift(p, 6 * tsclean.CLOCK)  # the first pictures are before 0 now
        data[at:at + 188] = p
    mixed.write_bytes(data)
    cleaner, logs = _clean(mixed, tmp_path / "out.ts", 1 << 16)
    assert said == [["Ad Removed", "Stream resumes at 0:07"]]
    assert "from 0:04 to 0:07" in logs[0]
    cleaner._first, cleaner._now = 0, (5, 100 * 3600 * tsclean.CLOCK)
    assert cleaner._elapsed(10) == 100 * 3600 * tsclean.CLOCK + 5


@needs_ffmpeg
@pytest.mark.parametrize("chunk", [1000, 1 << 16])
def test_the_ad_break_is_cut_out_if_the_screen_cant_be_written(tmp_path, monkeypatch, chunk):
    monkeypatch.setattr(tsclean, "can_write", lambda sps, pps: False)
    mixed = _make_ad_break(tmp_path)
    assert _decode_errors(mixed) > 0  # the fixture shows the bug
    out = tmp_path / "out.ts"
    cleaner, logs = _clean(mixed, out, chunk)

    assert _decode_errors(out) == 0
    assert len(cleaner.ranges) == 1
    start, end = cleaner.ranges[0]
    assert abs(start - 4.0) < 0.05 and 2.9 < end - start < 3.5
    assert logs == ["Left out 0:03 of pictures that can't be shown, 0:04 into the recording. "
                    "On Twitch that's an ad break."]
    # Every picture of the stream is there, one after the other. The
    # concat demuxer leaves 21 ms between the parts (their sound runs on
    # past the last picture), and that much may remain.
    v = _times(out, "v")
    assert len(v) == len(_times(tmp_path / "c1.ts", "v")) + len(_times(tmp_path / "c2.ts", "v"))
    for (a, d), (b, _) in zip(v, v[1:]):
        assert -0.002 < b - (a + d) < 0.025, f"gap in the pictures at {a:.3f}"
    # The sound carries on with them, and none of the ad's is left. Each
    # part's sound starts 80 ms before its first picture is shown (the
    # pictures wait for their B-frames), and the second part's first 80 ms
    # fall in the time of the ad, so they go with it.
    a = _times(out, "a")
    assert a[0][0] - v[0][0] < 0.1
    assert abs((a[-1][0] + a[-1][1]) - (v[-1][0] + v[-1][1])) < 0.1
    gaps = [q - (p + d) for (p, d), (q, _) in zip(a, a[1:]) if q - (p + d) > 0.002]
    assert len(gaps) <= 1 and all(g < 0.15 for g in gaps), gaps
    parts = len(_times(tmp_path / "c1.ts", "a")) + len(_times(tmp_path / "c2.ts", "a"))
    assert parts - 8 <= len(a) <= parts


@needs_ffmpeg
def test_a_clean_stream_comes_through_whole(tmp_path):
    src = tmp_path / "plain.ts"
    _encode(src, "testsrc2", 6, "-preset", "medium", "-bf", "3", "-g", "50")
    out = tmp_path / "out.ts"
    assert clean_file(src, out) == 0
    for stream in ("v", "a"):
        assert _times(out, stream) == _times(src, stream)


@needs_ffmpeg
def test_an_ad_before_any_good_picture_is_kept(tmp_path):
    """With nothing yet to show the settings work, a stream ClipClaw can't
    read is saved as it comes rather than lost."""
    mixed = _make_ad_break(tmp_path)
    (tmp_path / "list.txt").write_text("file ad.ts\nfile c2.ts\n")
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(tmp_path / "list.txt"),
         "-map", "0", "-c", "copy", "-f", "mpegts", str(mixed)],
        check=True, capture_output=True,
    )
    out = tmp_path / "out.ts"
    assert clean_file(mixed, out) == 0
    assert len(_times(out, "v")) == len(_times(mixed, "v"))


def test_anything_else_passes_through():
    junk = bytes(range(256)) * 10
    cleaner = TsCleaner()
    assert cleaner.feed(junk) + cleaner.flush() == junk


def test_clean_file_can_be_cancelled(tmp_path):
    src = tmp_path / "a.ts"
    src.write_bytes(b"\x47" + bytes(187))
    with pytest.raises(InterruptedError):
        clean_file(src, tmp_path / "b.ts", cancelled=lambda: True)


def _bits(*fields):
    """Bytes from (value, bits) pairs, with ("ue", v) and ("se", v) for
    Exp-Golomb numbers, padded with a stop bit."""
    s = ""
    for kind, v in fields:
        if kind == "ue":
            s += "0" * ((v + 1).bit_length() - 1) + format(v + 1, "b")
        elif kind == "se":
            s += _bits_str(2 * v - 1 if v > 0 else -2 * v)
        else:
            s += format(v, f"0{kind}b")
    s += "1"
    s += "0" * (-len(s) % 8)
    return bytes(int(s[i:i + 8], 2) for i in range(0, len(s), 8))


def _bits_str(v):
    return "0" * ((v + 1).bit_length() - 1) + format(v + 1, "b")


SPS = {"chroma": 1, "separate": False, "qp_offset": 0, "log2_frame_num": 4, "poc_type": 2,
       "gaps": False, "frame_mbs_only": True, "mbs": 1000}
PPS = {"sps": 0, "cabac": False, "bottom_poc": False, "slice_groups": 0, "refs0": 1, "refs1": 1,
       "weighted": False, "bipred": 0, "init_qp": 26, "deblocking": True, "redundant": False}


def _idr(frame_num=0, qp_delta=0, deblock=0):
    return b"\x65" + _bits(("ue", 0), ("ue", 7), ("ue", 0), (4, frame_num), ("ue", 0),
                           (2, 0), ("se", qp_delta), ("ue", deblock), ("se", 0), ("se", 0))


def test_read_slice_spots_impossible_headers():
    assert tsclean.read_slice(_idr(), SPS, PPS) == (0, True, False)
    assert tsclean.read_slice(_idr(frame_num=8), SPS, PPS) is None  # a keyframe is frame 0
    assert tsclean.read_slice(_idr(qp_delta=30), SPS, PPS) is None  # QP 56
    assert tsclean.read_slice(_idr(deblock=5), SPS, PPS) is None
    with pytest.raises(tsclean._Unknown):
        tsclean.read_slice(_idr()[:2], SPS, PPS, complete=False)


def test_only_the_oldest_held_sound_goes_when_too_much_is_held():
    cleaner = TsCleaner()
    cleaner._video = 256
    cleaner._group = tsclean._Group(1000, 1000)
    cleaner._held = [tsclean._Pes(257, 2000 + k, None) for k in range(tsclean.MAX_HELD + 5)]
    cleaner._release(cleaner._group.start, oldest=5)
    assert len(cleaner._held) == tsclean.MAX_HELD
    assert cleaner._held[0].pts == 2005
