"""AdCard: the "Ad Removed" pictures, written with a stream's own H.264
settings, and the silence that goes with them (see adcard)."""

import shutil
import subprocess

import pytest

from clipclaw import adcard, tsclean
from clipclaw.adcard import AdCard, can_write

needs_ffmpeg = pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="needs ffmpeg"
)


def _settings(tmp_path, size, *video):
    """The SPS and PPS x264 writes with these options, as bytes and as
    tsclean reads them."""
    es = tmp_path / "x.h264"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=size={size}:rate=25",
                    "-frames:v", "3", "-c:v", "libx264", *video, str(es)], check=True)
    data = es.read_bytes()
    nals = [data[s:e].rstrip(b"\x00") for s, e in tsclean._nals(data)]
    sps = next(n for n in nals if n[0] & 31 == 7)
    pps = next(n for n in nals if n[0] & 31 == 8)
    return sps, pps, tsclean.parse_sps(sps)[1], tsclean.parse_pps(pps)[1]


LINES = ["Ad Removed", "Stream resumes at 1:23:45 in block 006", "6:07:08 in the whole recording"]
YUV420 = ("-pix_fmt", "yuv420p")


@needs_ffmpeg
@pytest.mark.parametrize("size,video", [
    ("640x360", (*YUV420, "-profile:v", "baseline")),  # CAVLC
    ("640x360", (*YUV420, "-preset", "slow")),  # CABAC, weighted prediction, B-pyramid
    ("1920x1080", (*YUV420, "-preset", "ultrafast", "-qp", "40")),  # CAVLC, 8 lines cropped off
    ("1920x1080", (*YUV420, "-preset", "veryfast", "-qp", "12")),
    ("1080x1920", (*YUV420, "-profile:v", "main", "-bf", "0", "-qp", "51")),  # poc type 2
    ("854x480", (*YUV420, "-x264-params", "no-deblock=1:weightp=0:ref=1")),
    ("426x240", (*YUV420, "-x264-params", "fake-interlaced=1")),
    ("640x360", (*YUV420, "-color_range", "pc")),
    ("160x90", YUV420),
])
def test_every_picture_decodes_to_the_very_same_pixels(tmp_path, size, video):
    settings = _settings(tmp_path, size, *video)
    assert can_write(*settings[2:])
    card = AdCard(*settings, LINES)
    es = tmp_path / "card.h264"
    # More than the frame numbers and picture order can count to, twice.
    data = card.picture(True) + b"".join(card.picture(False) for _ in range(40))
    es.write_bytes(data + card.picture(True) + card.picture(False))
    run = subprocess.run(["ffmpeg", "-v", "error", "-f", "h264", "-i", str(es), "-fps_mode", "passthrough",
                          "-pix_fmt", "yuvj420p" if card.sps.get("full_range") else "yuv420p",
                          "-f", "rawvideo", "-"],
                         capture_output=True, check=True)
    assert run.stderr == b""
    w, h = map(int, size.split("x"))
    left, _, top, _ = card.sps["crop"]
    want = b"".join(card._luma[(top + y) * card.width + left:][:w] for y in range(h))
    want += b"\x80" * (w * h // 2)
    assert len(run.stdout) == 43 * len(want)
    assert all(run.stdout[k * len(want):(k + 1) * len(want)] == want for k in range(43))

    # White words in the middle, on black.
    black, white = (1, 254) if "pc" in video else (16, 235)
    luma = want[:w * h]
    assert min(luma) == black and max(luma) > white - 60
    lit = [k for k, v in enumerate(luma) if v > (black + white) // 2]
    xs, ys = [k % w for k in lit], [k // w for k in lit]
    assert abs(min(xs) + max(xs) - w) < 0.02 * w and abs(min(ys) + max(ys) - h) < 0.04 * h
    assert 0.5 * w < max(xs) - min(xs) < 0.9 * w


@needs_ffmpeg
@pytest.mark.parametrize("video", [
    ("-pix_fmt", "yuv420p10le"),
    ("-pix_fmt", "yuv444p"),
    (*YUV420, "-flags", "+ildct"),
])
def test_settings_it_cant_write_are_refused(tmp_path, video):
    assert not can_write(*_settings(tmp_path, "640x360", *video)[2:])


@needs_ffmpeg
@pytest.mark.parametrize("rate,channels", [(48000, 2), (44100, 2), (48000, 1), (48000, 6)])
def test_silent_frames_decode_as_silence(tmp_path, rate, channels):
    real = tmp_path / "real.aac"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"sine=sample_rate={rate}", "-t", "1",
                    "-ac", str(channels), "-c:a", "aac", str(real)], check=True)
    head = adcard.adts_frames(real.read_bytes())[-1]
    frame, got_rate = adcard.silent_frame(head)
    assert got_rate == rate
    assert len(adcard.adts_frames(frame * 5)) == 5
    quiet = tmp_path / "quiet.aac"
    quiet.write_bytes(frame * 20)
    run = subprocess.run(["ffmpeg", "-v", "error", "-i", str(quiet), "-f", "s16le", "-"],
                         capture_output=True, check=True)
    assert run.stderr == b""
    assert run.stdout == bytes(20 * 1024 * channels * 2)


def test_sound_it_doesnt_know_gets_no_silence():
    assert adcard.silent_frame(bytes((0xFF, 0xF1, 0x0C, 0x80, 0, 0xFF, 0xFC))) is None  # AAC Main
    assert adcard.silent_frame(bytes((0xFF, 0xF1, 0x4C, 0x00, 0, 0xFF, 0xFC))) is None  # no channel count
    assert adcard.adts_frames(b"\x0b\x77 not AAC") == []


def test_ts_packets_hold_what_went_in():
    for size in list(range(1, 400)) + [5000]:
        es = bytes(k % 251 for k in range(size))
        for key, pcr, dts in ((True, 900, 90), (False, None, 90), (False, None, 100)):
            packets = tsclean._packets(256, 0xE0, 100, dts, es, key=key, pcr=pcr)
            assert all(len(p) == 188 and p[0] == 0x47 for p in packets)
            assert [bool(p[1] & 0x40) for p in packets] == [True] + [False] * (len(packets) - 1)
            body = b"".join(bytes(p[5 + p[4]:] if p[3] & 0x20 else p[4:]) for p in packets)
            assert tsclean.TsCleaner._pes_header(body)[0] == 100
            assert body[9 + body[8]:] == es
            assert pcr is None or tsclean._read_pcr(packets[0]) == pcr
