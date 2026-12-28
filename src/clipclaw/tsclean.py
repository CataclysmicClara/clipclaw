"""Replace the H.264 pictures in an MPEG-TS recording that can't be shown.

Twitch puts its ads into the stream itself, made by a different encoder
from the streamer's. The ads reach yt-dlp's ffmpeg without the settings
their pictures were made with (H.264 calls them the SPS and PPS), and
ffmpeg's MPEG-TS muxer fills in the stream's own settings in front of each
ad keyframe. A picture read with the wrong settings comes out as coloured
blocks, and every ad picture is lost that way. ffmpeg also prints a stream
of "illegal memory management control operation" and "reference count
overflow" lines as it goes.

Those pictures can't be repaired, because their real settings are gone.
What gives them away is the header at the start of each picture. Read with
the wrong settings, its fields come out impossible: a keyframe whose frame
number isn't 0, a quantiser above 51, a deblocking choice above 2, more
reference pictures than H.264 allows, or frame numbers that don't follow
on from each other. TsCleaner reads the header of every picture the way a
decoder would, and takes out each picture group (a keyframe and the
pictures up to the next one) that fails, with the sound that plays over
it. In its place goes a black screen that says "Ad Removed" (see adcard),
with silence, for exactly as long. So everything after the ad break stays
at the time it was streamed. The screen also gives the time the stream
resumes, so nothing of an ad break is given back until its end is known.

If the stream uses H.264 settings adcard can't write, the ad break is cut
out instead, and everything after it moves forward to close the gap.

It only takes out a group whose settings have already worked for an
earlier group in the same recording, so a stream it can't read is saved as
it comes rather than lost.

It works on the bytes as they arrive, so it sits between yt-dlp and the
block saver, and clean_file() runs it over a whole recording.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from .adcard import AAC_SAMPLES, AdCard, adts_frames, can_write, silent_frame

TS_PACKET = 188
SYNC = 0x47
PTS_WRAP = 1 << 33
CLOCK = 90000  # PES and PCR times count 90 kHz ticks

# Bytes kept from the start of each picture: enough to get past its
# parameter sets and SEI messages to the first slice header.
HEAD_BYTES = 16384
# Bytes of a slice read for its header.
SLICE_HEAD = 1024
# A group fails when its keyframe does, or when at least this share of
# its checked pictures does.
BAD_SHARE = 0.25
# A group with no keyframe in this long is decided anyway (90 kHz ticks).
MAX_GROUP = 10 * CLOCK
# Sound waiting for its pictures is let go past this many runs, in case
# the pictures stop.
MAX_HELD = 3000

# The next group can start this long after an ad group and the "Ad Removed"
# screen still runs on until it. Past that the stream's clock has jumped.
MAX_FILL = 600 * CLOCK
# An ad break this long is given back without waiting for its end, in case
# it isn't one and the rest of the stream can't be read either.
MAX_WAIT = 15 * 60 * CLOCK
# The ad often starts a few hundredths of a second after the stream's last
# picture ends. The screen covers a gap this short too. (If a new block
# starts there, joining the blocks would lose the gap.)
SMALL_GAP = CLOCK // 2
# Silent AAC frames in one PES.
SILENT_RUN = 8
# From one keyframe of the "Ad Removed" screen to the next. A new block can
# only start on a keyframe.
CARD_KEYFRAMES = 2 * CLOCK

H264_STREAM_TYPE = 0x1B
AAC_STREAM_TYPE = 0x0F
# The profiles whose SPS has the chroma format, bit depth and scaling
# lists before log2_max_frame_num.
HIGH_PROFILES = {100, 110, 122, 244, 44, 83, 86, 118, 128, 138, 139, 134, 135}
# slice_type % 5
P, B, I, SP, SI = 0, 1, 2, 3, 4


class _Bits:
    """Reads bits, and H.264's Exp-Golomb numbers, from bytes."""

    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0

    def u(self, n: int) -> int:
        v = 0
        for _ in range(n):
            byte = self.data[self.pos >> 3]  # IndexError past the end
            v = (v << 1) | ((byte >> (7 - (self.pos & 7))) & 1)
            self.pos += 1
        return v

    def ue(self) -> int:
        zeros = 0
        while self.u(1) == 0:
            zeros += 1
            if zeros > 31:
                raise ValueError("not an Exp-Golomb number")
        return (1 << zeros) - 1 + self.u(zeros)

    def se(self) -> int:
        k = self.ue()
        return (k + 1) // 2 if k & 1 else -(k // 2)


def _rbsp(nal: bytes) -> bytes:
    """The NAL's payload without its emulation prevention bytes."""
    if b"\x00\x00\x03" not in nal:
        return nal
    out = bytearray()
    zeros = 0
    for b in nal:
        if zeros >= 2 and b == 3:
            zeros = 0
            continue
        out.append(b)
        zeros = zeros + 1 if b == 0 else 0
    return bytes(out)


def parse_sps(nal: bytes) -> Tuple[int, dict]:
    """(sps id, the fields a slice header needs) from an SPS NAL."""
    b = _Bits(_rbsp(nal[1:]))
    profile = b.u(8)
    b.u(16)  # constraint flags and level
    sps_id = b.ue()
    f = {"chroma": 1, "separate": False, "qp_offset": 0, "chroma_depth": 0}
    if profile in HIGH_PROFILES:
        f["chroma"] = b.ue()
        if f["chroma"] == 3:
            f["separate"] = bool(b.u(1))
        f["qp_offset"] = 6 * b.ue()  # bit depth, luma
        f["chroma_depth"] = b.ue()  # above 8 bits
        b.u(1)
        if b.u(1):  # seq_scaling_matrix_present_flag
            for i in range(12 if f["chroma"] == 3 else 8):
                if b.u(1):
                    last = following = 8
                    for _ in range(16 if i < 6 else 64):
                        if following:
                            following = (last + b.se() + 256) % 256
                        last = following or last
    if f["separate"]:
        f["chroma"] = 0  # ChromaArrayType
    f["log2_frame_num"] = b.ue() + 4
    f["poc_type"] = b.ue()
    if f["log2_frame_num"] > 16 or f["poc_type"] > 2:
        raise ValueError("not an SPS")
    if f["poc_type"] == 0:
        f["log2_poc_lsb"] = b.ue() + 4
    elif f["poc_type"] == 1:
        f["poc_always_zero"] = bool(b.u(1))
        b.se()
        b.se()
        for _ in range(b.ue()):
            b.se()
    f["max_refs"] = b.ue()
    f["gaps"] = bool(b.u(1))
    width = b.ue() + 1
    height = b.ue() + 1
    f["frame_mbs_only"] = bool(b.u(1))
    f["mbs"] = width * height * (1 if f["frame_mbs_only"] else 2)
    f["mb_width"] = width
    try:
        _read_sps_end(b, f)
    except (IndexError, ValueError):
        pass  # only adcard needs these
    return sps_id, f


def _read_sps_end(b: _Bits, f: dict) -> None:
    """The rest of an SPS, as far as adcard needs it: "mbaff", "crop"
    (left, right, top, bottom, in pixels of a 4:2:0 picture) and
    "full_range"."""
    f["mbaff"] = not f["frame_mbs_only"] and bool(b.u(1))
    b.u(1)  # direct_8x8_inference_flag
    crop = (0, 0, 0, 0)
    if b.u(1):
        tall = 2 if f["frame_mbs_only"] else 4
        crop = (2 * b.ue(), 2 * b.ue(), tall * b.ue(), tall * b.ue())
    f["crop"] = crop
    if b.u(1):  # vui_parameters_present_flag
        if b.u(1) and b.u(8) == 255:  # the pixels' shape
            b.u(32)
        if b.u(1):  # overscan
            b.u(1)
        if b.u(1):  # video_signal_type_present_flag
            b.u(3)
            f["full_range"] = bool(b.u(1))


def parse_pps(nal: bytes) -> Tuple[int, dict]:
    """(pps id, the fields a slice header needs) from a PPS NAL."""
    b = _Bits(_rbsp(nal[1:]))
    pps_id = b.ue()
    f = {"id": pps_id, "sps": b.ue()}
    f["cabac"] = bool(b.u(1))
    f["bottom_poc"] = bool(b.u(1))
    f["slice_groups"] = b.ue()
    if f["slice_groups"]:
        return pps_id, f  # not checked: nobody uses these
    f["refs0"] = b.ue() + 1
    f["refs1"] = b.ue() + 1
    f["weighted"] = bool(b.u(1))
    f["bipred"] = b.u(2)
    f["init_qp"] = 26 + b.se()
    b.se()  # pic_init_qs
    b.se()  # chroma_qp_index_offset
    f["deblocking"] = bool(b.u(1))
    b.u(1)  # constrained_intra_pred_flag
    f["redundant"] = bool(b.u(1))
    return pps_id, f


class _Unknown(Exception):
    """A slice header runs past the bytes there are to read."""


def _within(v: int, lo: int, hi: int) -> bool:
    return lo <= v <= hi


def read_slice(nal: bytes, sps: dict, pps: dict,
               complete: bool = True) -> Optional[Tuple[int, bool, bool]]:
    """(frame_num, is a reference, resets frame numbers) if a picture's
    first slice header reads as a possible one with these settings, None
    if some field comes out impossible. Raises _Unknown if the header runs
    past the end of nal and nal isn't the whole slice (complete False)."""
    try:
        return _read_slice(nal, sps, pps)
    except IndexError:
        if complete and len(nal) <= SLICE_HEAD:
            return None
        raise _Unknown
    except ValueError:
        return None


def _read_slice(nal: bytes, sps: dict, pps: dict) -> Optional[Tuple[int, bool, bool]]:
    b = _Bits(_rbsp(nal[1:SLICE_HEAD]))
    ref = bool(nal[0] & 0x60)
    idr = nal[0] & 0x1F == 5
    if b.ue() >= sps["mbs"]:  # first_mb_in_slice
        return None
    slice_type = b.ue()
    if slice_type > 9:
        return None
    kind = slice_type % 5
    b.ue()  # pic_parameter_set_id
    if sps["separate"] and b.u(2) > 2:
        return None
    frame_num = b.u(sps["log2_frame_num"])
    field = False
    if not sps["frame_mbs_only"]:
        field = bool(b.u(1))
        if field:
            b.u(1)
    if idr:
        if kind not in (I, SI) or frame_num or not ref:
            return None
        if b.ue() > 65535:  # idr_pic_id
            return None
    if sps["poc_type"] == 0:
        b.u(sps["log2_poc_lsb"])
        if pps["bottom_poc"] and not field:
            b.se()
    elif sps["poc_type"] == 1 and not sps["poc_always_zero"]:
        b.se()
        if pps["bottom_poc"] and not field:
            b.se()
    if pps["redundant"] and b.ue() > 127:
        return None
    if kind == B:
        b.u(1)  # direct_spatial_mv_pred_flag
    refs = [pps["refs0"], pps["refs1"]]
    if kind in (P, SP, B):
        if b.u(1):  # num_ref_idx_active_override_flag
            refs[0] = b.ue() + 1
            if kind == B:
                refs[1] = b.ue() + 1
        most = 32 if field else 16
        if refs[0] > most or (kind == B and refs[1] > most):
            return None
    lists = 2 if kind == B else 0 if kind in (I, SI) else 1
    for l in range(lists):
        if b.u(1):  # ref_pic_list_modification_flag
            changes = 0
            while True:
                idc = b.ue()
                if idc == 3:
                    break
                if idc > 2 or changes >= refs[l]:
                    return None
                b.ue()
                changes += 1
    if (pps["weighted"] and kind in (P, SP)) or (pps["bipred"] == 1 and kind == B):
        if b.ue() > 7:  # luma_log2_weight_denom
            return None
        if sps["chroma"] and b.ue() > 7:
            return None
        for l in range(lists):
            for _ in range(refs[l]):
                if b.u(1):
                    w, o = b.se(), b.se()
                    if not (_within(w, -128, 127) and _within(o, -128, 127)):
                        return None
                if sps["chroma"] and b.u(1):
                    for _ in range(2):
                        w, o = b.se(), b.se()
                        if not (_within(w, -128, 127) and _within(o, -128, 127)):
                            return None
    reset = False
    if ref:
        if idr:
            b.u(2)
        elif b.u(1):  # adaptive_ref_pic_marking_mode_flag
            for _ in range(70):
                op = b.ue()
                if op == 0:
                    break
                if op > 6:
                    return None
                if op == 5:
                    reset = True
                if op in (1, 2, 3, 4, 6):
                    b.ue()
                if op == 3:
                    b.ue()
            else:
                return None
    if pps["cabac"] and kind not in (I, SI) and b.ue() > 2:
        return None
    if not _within(pps["init_qp"] + b.se(), -sps["qp_offset"], 51):
        return None
    if kind in (SP, SI):
        if kind == SP:
            b.u(1)
        b.se()
    if pps["deblocking"]:
        idc = b.ue()
        if idc > 2:
            return None
        if idc != 1:
            a, c = b.se(), b.se()
            if not (_within(a, -6, 6) and _within(c, -6, 6)):
                return None
    return frame_num, ref, reset


def _nals(es: bytes) -> List[Tuple[int, int]]:
    """(start, end) of each NAL in an Annex B byte stream. The last one
    runs to the end of what's there."""
    starts = []
    i = es.find(b"\x00\x00\x01")
    while i >= 0:
        starts.append(i + 3)
        i = es.find(b"\x00\x00\x01", i + 3)
    spans = []
    for k, s in enumerate(starts):
        e = starts[k + 1] - 3 if k + 1 < len(starts) else len(es)
        spans.append((s, e))
    return spans


def _read_ts(b: bytes) -> int:
    return ((b[0] >> 1) & 7) << 30 | b[1] << 22 | (b[2] >> 1) << 15 | b[3] << 7 | b[4] >> 1


def _write_ts(b: bytearray, at: int, ts: int) -> None:
    ts %= PTS_WRAP
    b[at] = (b[at] & 0xF0) | ((ts >> 30) & 7) << 1 | 1
    b[at + 1] = (ts >> 22) & 0xFF
    b[at + 2] = ((ts >> 15) & 0x7F) << 1 | 1
    b[at + 3] = (ts >> 7) & 0xFF
    b[at + 4] = (ts & 0x7F) << 1 | 1


def _read_pcr(p: bytes) -> int:
    """The stream's clock from a TS packet that has it."""
    return p[6] << 25 | p[7] << 17 | p[8] << 9 | p[9] << 1 | p[10] >> 7


def _since(t: int, base: int) -> int:
    """Ticks from base to t, negative if t is before it, across the wrap."""
    return (t - base + PTS_WRAP // 2) % PTS_WRAP - PTS_WRAP // 2


def _packets(pid: int, stream_id: int, pts: int, dts: int, es: bytes,
             key: bool = False, pcr: Optional[int] = None) -> List[bytearray]:
    """A PES with es in it, as TS packets. key marks a keyframe, and pcr
    puts the stream's clock in the first packet."""
    times = bytearray(b"\x21" + bytes(4))
    _write_ts(times, 0, pts)
    if dts != pts:
        times[0] |= 0x10
        times += b"\x11" + bytes(4)
        _write_ts(times, 5, dts)
    length = 3 + len(times) + len(es)
    if stream_id == 0xE0 or length > 0xFFFF:
        length = 0  # video doesn't have to say
    pes = (b"\x00\x00\x01" + bytes([stream_id, length >> 8, length & 0xFF, 0x80,
                                    0xC0 if dts != pts else 0x80, len(times)]) + times + es)
    out = []
    at = 0
    while at < len(pes):
        extra = b""  # the adaptation field, without its length
        if at == 0 and (key or pcr is not None):
            extra = bytes([0x40 * key | 0x10 * (pcr is not None)])
            if pcr is not None:
                pcr %= PTS_WRAP
                extra += bytes([pcr >> 25 & 0xFF, pcr >> 17 & 0xFF, pcr >> 9 & 0xFF,
                                pcr >> 1 & 0xFF, (pcr & 1) << 7 | 0x7E, 0])
        room = TS_PACKET - 4 - (1 + len(extra) if extra else 0)
        body = pes[at:at + room]
        at += len(body)
        field = b""
        if extra or len(body) < room:
            size = TS_PACKET - 5 - len(body)
            if size and not extra:
                extra = b"\x00"
            field = bytes([size]) + extra + b"\xff" * (size - len(extra))
        out.append(bytearray(bytes([SYNC, (0x40 if at == len(body) else 0) | pid >> 8, pid & 0xFF,
                                    0x30 if field else 0x10]) + field + body))
    return out


def _clock(ticks: int) -> str:
    s = max(0, round(ticks / CLOCK))
    h, m, s = s // 3600, s // 60 % 60, s % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _player_clock(ticks: int) -> str:
    """The time a player shows at this point: the seconds that are over."""
    return _clock(ticks // CLOCK * CLOCK)


class _Pes:
    """One PES (a picture, or a run of sound) and its TS packets."""

    def __init__(self, pid: int, pts: Optional[int], dts: Optional[int], made: bool = False):
        self.pid = pid
        self.made = made  # part of an "Ad Removed" screen
        self.key = False  # a keyframe
        self.pts = pts
        self.dts = dts if dts is not None else pts
        self.packets: List[bytearray] = []
        self.es = bytearray()


class _Group:
    """A keyframe and the pictures after it, up to the next keyframe."""

    def __init__(self, start: Optional[int], dts: Optional[int]):
        self.start = start  # the first picture's pts
        self.first_dts = dts
        self.last = start
        self.pictures: List[_Pes] = []
        self.checked = 0
        self.bad = 0
        self.key_bad = False
        self.sps: set = set()  # the SPS bytes its pictures were read with
        self.settings: Optional[tuple] = None  # (SPS, PPS, as read) of its first

    @property
    def failed(self) -> bool:
        return self.key_bad or (self.checked > 0 and self.bad >= BAD_SHARE * self.checked)


class _Silence:
    """Silent AAC frames that carry on from the sound before an ad."""

    def __init__(self, frame: bytes, rate: int, start: int):
        self.frame = frame
        self.rate = rate
        self.start = start  # when the first one plays
        self.sent = 0

    def at(self, k: int) -> int:
        return self.start + k * AAC_SAMPLES * CLOCK // self.rate

    def until(self, pid: int, end: int) -> List[_Pes]:
        """The frames still to come that end by end."""
        count = 0
        while _since(end, self.at(self.sent + count + 1)) >= 0:
            count += 1
        runs = []
        while count:
            n = min(count, SILENT_RUN)
            pts = self.at(self.sent) % PTS_WRAP
            pes = _Pes(pid, pts, None, made=True)
            pes.packets = _packets(pid, 0xC0, pts, pts, self.frame * n)
            runs.append(pes)
            self.sent += n
            count -= n
        return runs


class TsCleaner:
    """Takes MPEG-TS bytes with feed() and gives them back with an "Ad
    Removed" screen and silence in place of the picture groups whose
    headers can't be read with the stream's own settings. Anything it
    can't make sense of passes through as it is.

    If what it gives back is cut into blocks by ffmpeg's segment muxer,
    block_seconds is how long they are (0 if it isn't), so the screen can
    say which block the stream resumes in."""

    def __init__(self, log: Optional[Callable[[str], None]] = None, block_seconds: int = 0):
        self.log = log or (lambda m: None)
        self.block_seconds = block_seconds
        self._rest = b""
        self._pmt_pid: Optional[int] = None
        self._video: Optional[int] = None
        self._cc: Dict[int, int] = {}
        self._sps: Dict[int, dict] = {}
        self._sps_raw: Dict[int, bytes] = {}
        self._pps: Dict[int, dict] = {}
        self._passed: set = set()  # SPS bytes a group has passed with
        self._picture: Optional[_Pes] = None  # the picture coming in
        self._group: Optional[_Group] = None  # the group being gathered
        self._last_ref: Optional[int] = None  # frame number to follow on from
        self._sound: Dict[int, _Pes] = {}  # the sound run coming in, by pid
        self._held: List[_Pes] = []  # sound waiting for its pictures
        self._first: Optional[int] = None  # the first picture's time
        self._now: Tuple[int, int] = (0, 0)  # a recent picture's pts and _elapsed
        self._dropping = False
        self._drop_start = 0
        self._drop_end = 0
        # Taken out: [start, end), and how much of it was cut (0 if an
        # "Ad Removed" screen went in).
        self._ranges: List[Tuple[int, int, int]] = []
        self._offset = 0
        self.taken_out = 0  # 90 kHz ticks
        # For the "Ad Removed" screen.
        self._pps_raw: Dict[int, bytes] = {}
        self._good: Optional[tuple] = None  # the last passed group's settings
        self._cutting = False  # this ad break is cut out, with no screen
        self._filled = 0  # how far the screen of this ad break has got
        self._starts: Dict[int, int] = {}  # when each stream first plays
        self._block = 0  # the block the last keyframe given back goes into
        self._block_start = 0
        self._frame = CLOCK / 30  # from one picture to the next
        self._delay = 0  # from a keyframe's dts to its pts
        self._good_end: Optional[int] = None  # when that group's last picture ends
        self._pcr_pid: Optional[int] = None
        self._pcr_lead: Optional[int] = None  # from the clock to a picture's dts
        self._last_dts: Optional[int] = None  # the last picture given back
        self._aac: set = set()  # the pids of AAC sound
        self._last_sound: Dict[int, Tuple[int, List[bytearray]]] = {}
        self._silence: Dict[int, _Silence] = {}

    # -- bytes in, bytes out ------------------------------------------

    def feed(self, data: bytes) -> bytes:
        buf = self._rest + data
        out = bytearray()
        i = 0
        n = len(buf)
        while n - i >= TS_PACKET:
            if buf[i] != SYNC:
                # Lost the packet boundary: find it again.
                j = buf.find(bytes([SYNC]), i + 1)
                while j >= 0 and j + TS_PACKET < n and buf[j + TS_PACKET] != SYNC:
                    j = buf.find(bytes([SYNC]), j + 1)
                if j < 0:
                    i = n
                    break
                out += buf[i:j]
                i = j
                continue
            out += self._packet(bytearray(buf[i:i + TS_PACKET]))
            i += TS_PACKET
        self._rest = buf[i:]
        return bytes(out)

    def flush(self) -> bytes:
        """The end of the stream: decide and give back what's held."""
        out = bytearray()
        if self._picture is not None:
            out += self._picture_done(self._picture)
            self._picture = None
        if self._group is not None:
            out += self._close_group()
            self._group = None
        if self._dropping:
            if not self._cutting:
                out += self._fill(self._drop_end, None)
            self._close_range(self._drop_end)
        self._held.extend(self._sound.values())
        self._sound = {}
        out += self._release(None)
        out += self._rest
        self._rest = b""
        return bytes(out)

    @property
    def ranges(self) -> List[Tuple[float, float]]:
        """What was taken out, in seconds from the first picture."""
        base = self._first or 0
        return [(_since(a, base) / CLOCK, _since(b, base) / CLOCK) for a, b, _ in self._ranges]

    def _elapsed(self, t: int) -> int:
        """Ticks from the first picture to t. The times in the stream start
        again from 0 every 26.5 hours, and this doesn't."""
        if self._first is None:
            return 0
        return self._now[1] + _since(t, self._now[0])

    # -- packets ------------------------------------------------------

    def _packet(self, p: bytearray) -> bytes:
        pid = ((p[1] & 0x1F) << 8) | p[2]
        pusi = bool(p[1] & 0x40)
        afc = (p[3] >> 4) & 3
        start = 4
        if afc & 2:
            start += 1 + p[4]
        payload = bytes(p[start:]) if afc & 1 and start < TS_PACKET else b""
        if pid == 0 and pusi and payload:
            self._read_pat(payload)
        elif pid == self._pmt_pid and pusi and payload:
            self._read_pmt(payload)
        if self._video is None or pid in (0, self._pmt_pid, 0x1FFF):
            return self._out(p)
        if pid == self._video:
            return self._video_packet(p, pusi, payload)
        return self._sound_packet(p, pid, pusi, payload)

    def _read_pat(self, payload: bytes) -> None:
        try:
            q = payload[1 + payload[0]:]
            length = ((q[1] & 0x0F) << 8) | q[2]
            for j in range(8, 3 + length - 4, 4):
                program = (q[j] << 8) | q[j + 1]
                if program:
                    self._pmt_pid = ((q[j + 2] & 0x1F) << 8) | q[j + 3]
                    return
        except IndexError:
            pass

    def _read_pmt(self, payload: bytes) -> None:
        if self._video is not None:
            return
        try:
            q = payload[1 + payload[0]:]
            length = ((q[1] & 0x0F) << 8) | q[2]
            info = ((q[10] & 0x0F) << 8) | q[11]
            self._pcr_pid = ((q[8] & 0x1F) << 8) | q[9]
            j = 12 + info
            while j + 5 <= 3 + length - 4:
                pid = ((q[j + 1] & 0x1F) << 8) | q[j + 2]
                if q[j] == H264_STREAM_TYPE and self._video is None:
                    self._video = pid
                elif q[j] == AAC_STREAM_TYPE:
                    self._aac.add(pid)
                j += 5 + (((q[j + 3] & 0x0F) << 8) | q[j + 4])
        except IndexError:
            return

    def _out(self, p: bytearray) -> bytes:
        """A packet that's kept, with its continuity counter put right
        for the packets left out before it."""
        pid = ((p[1] & 0x1F) << 8) | p[2]
        if pid != 0x1FFF:
            has_payload = (p[3] >> 4) & 1
            cc = self._cc.get(pid)
            if cc is None:
                cc = p[3] & 0x0F
            elif has_payload:
                cc = (cc + 1) & 0x0F
            self._cc[pid] = cc
            p[3] = (p[3] & 0xF0) | cc
        return bytes(p)

    @staticmethod
    def _pes_header(payload: bytes) -> Tuple[Optional[int], Optional[int], int]:
        """(pts, dts, header length) of a PES starting in payload."""
        if len(payload) < 9 or payload[:3] != b"\x00\x00\x01":
            return None, None, 0
        flags = payload[7] >> 6
        pts = dts = None
        if flags & 2 and len(payload) >= 14:
            pts = _read_ts(payload[9:14])
        if flags == 3 and len(payload) >= 19:
            dts = _read_ts(payload[14:19])
        return pts, dts, 9 + payload[8]

    def _video_packet(self, p: bytearray, pusi: bool, payload: bytes) -> bytes:
        if pusi:
            out = b""
            if self._picture is not None:
                out = self._picture_done(self._picture)
            pts, dts, hlen = self._pes_header(payload)
            pes = _Pes(self._video, pts, dts)
            pes.es += payload[hlen:]
            pes.packets.append(p)
            self._picture = pes
            if self._first is None and pts is not None:
                self._first = pts
                self._now = (pts, 0)
                self._starts[self._video] = pts
            return out
        pes = self._picture
        if pes is None:
            return self._out(p)  # before the first picture
        pes.packets.append(p)
        if len(pes.es) < HEAD_BYTES:
            pes.es += payload
        return b""

    def _sound_packet(self, p: bytearray, pid: int, pusi: bool, payload: bytes) -> bytes:
        if pusi:
            prev = self._sound.pop(pid, None)
            if prev is not None:
                self._held.append(prev)
            pts, dts, _ = self._pes_header(payload)
            pes = _Pes(pid, pts, dts)
            pes.packets.append(p)
            self._sound[pid] = pes
            if pts is not None and pid in self._aac:
                self._starts.setdefault(pid, pts)
        else:
            pes = self._sound.get(pid)
            if pes is None:
                return self._out(p)
            pes.packets.append(p)
        if self._group is None:
            return self._release(None)
        if len(self._held) > MAX_HELD:
            return self._release(self._group.start, oldest=len(self._held) - MAX_HELD)
        return b""

    # -- checking -----------------------------------------------------

    def _read_picture(self, pes: _Pes) -> Tuple[bool, Optional[tuple], Optional[tuple]]:
        """(is a keyframe, what its first slice header reads as, the SPS
        and PPS it was read with: their bytes, and as read). The reading is
        None if the header is impossible, () if it couldn't be checked, or
        (frame_num, is a reference, resets frame numbers, frame numbers
        wrap at, gaps allowed)."""
        es = bytes(pes.es)
        capped = len(pes.es) >= HEAD_BYTES
        for s, e in _nals(es):
            if s >= e:
                continue
            nal = es[s:e]
            kind = nal[0] & 0x1F
            whole = not (capped and e == len(es))
            if kind == 7 and whole:
                try:
                    sid, fields = parse_sps(nal)
                except (IndexError, ValueError):
                    continue
                self._sps[sid] = fields
                self._sps_raw[sid] = nal.rstrip(b"\x00")
            elif kind == 8 and whole:
                try:
                    pid, fields = parse_pps(nal)
                except (IndexError, ValueError):
                    continue
                self._pps[pid] = fields
                self._pps_raw[pid] = nal.rstrip(b"\x00")
            elif kind in (1, 5):
                idr = kind == 5
                try:
                    b = _Bits(_rbsp(nal[1:32]))
                    b.ue()
                    b.ue()
                    pps = self._pps.get(b.ue())
                except (IndexError, ValueError):
                    return idr, (), None
                if pps is None or pps["slice_groups"] or pps["sps"] not in self._sps:
                    return idr, (), None
                sps = self._sps[pps["sps"]]
                raw = (self._sps_raw[pps["sps"]], self._pps_raw[pps["id"]], sps, pps)
                try:
                    got = read_slice(nal, sps, pps, complete=whole)
                except _Unknown:
                    return idr, (), raw
                if got is None:
                    return idr, None, raw
                return idr, got + (1 << sps["log2_frame_num"], sps["gaps"]), raw
        return False, (), None

    def _picture_done(self, pes: _Pes) -> bytes:
        """Check a picture that has all come in, and put it in its group."""
        idr, got, raw = self._read_picture(pes)
        pes.es = bytearray()
        pes.key = idr
        if pes.pts is not None:
            self._now = (pes.pts, self._elapsed(pes.pts))
        out = b""
        g = self._group
        if g is not None and (idr or (pes.dts is not None and g.first_dts is not None
                                      and _since(pes.dts, g.first_dts) > MAX_GROUP)):
            out = self._close_group(pes.pts)
            g = None
        if g is None:
            g = self._group = _Group(pes.pts, pes.dts)
        g.pictures.append(pes)
        if pes.pts is not None and (g.last is None or _since(pes.pts, g.last) > 0):
            g.last = pes.pts
        if raw:
            g.sps.add(raw[0])
            g.settings = g.settings or raw
        if got is None:
            g.checked += 1
            g.bad += 1
            g.key_bad = g.key_bad or idr
            self._last_ref = None
        elif got:
            frame_num, ref, reset, wrap, gaps = got
            if idr:
                g.checked += 1
                self._last_ref = 0
            elif self._last_ref is None or gaps:
                # Nothing to follow on from: take this picture's word.
                self._last_ref = frame_num if ref else (frame_num - 1) % wrap
                if gaps:
                    g.checked += 1
            elif frame_num in (self._last_ref, (self._last_ref + 1) % wrap):
                g.checked += 1
                if ref:
                    self._last_ref = frame_num
            else:
                g.checked += 1
                g.bad += 1
                self._last_ref = None
                return out
            if reset:
                self._last_ref = 0
        else:
            self._last_ref = None
        return out

    def _close_group(self, horizon: Optional[int] = None) -> bytes:
        """Decide a group, give back its pictures if they're kept, and the
        sound that plays before horizon (the next group's start)."""
        g = self._group
        self._group = None
        drop = (g.failed and g.start is not None and bool(g.sps & self._passed))
        out = bytearray()
        pictures = g.pictures
        if drop:
            if not self._dropping:
                self._dropping = True
                self._drop_start = self._filled = g.start
                if self._good_end is not None and 0 < _since(g.start, self._good_end) < SMALL_GAP:
                    self._filled = self._good_end
                self._cutting = self._good is None or not can_write(*self._good[2:])
            pictures = []
            if self._cutting:
                self._drop_end = g.last
            else:
                # The screen plays until the next group starts, or as long
                # as this group did if there's no telling.
                end = horizon
                own_end = round(g.last + self._frame) % PTS_WRAP
                if end is None or not 0 < _since(end, g.start) < _since(own_end, g.start) + MAX_FILL:
                    end = own_end
                self._drop_end = end
        else:
            if self._dropping and g.start is not None:
                if self._cutting:
                    self._drop_end = g.start
                else:
                    # The screen's last dts has to come before this group's.
                    self._delay = max(self._delay, self._delay_of(g))
                    out += self._fill(self._drop_end, g.pictures[0].key)
                self._close_range(self._drop_end)
            if not g.failed:
                self._passed |= g.sps
                self._learn(g)
        items: List[Tuple[int, int, _Pes]] = []
        for k, pes in enumerate(pictures):
            items.append((self._order(pes.dts, horizon), k, pes))
        sound = self._take_sound(horizon)
        for k, pes in enumerate(sound):
            items.append((self._order(pes.pts, horizon), len(pictures) + k, pes))
        items.sort(key=lambda t: (t[0], t[1]))
        for _, _, pes in items:
            out += self._send(pes)
        if (drop and not self._cutting
                and _since(self._drop_end, self._filled) > MAX_WAIT):
            out += self._fill(self._drop_end, None)
        return bytes(out)

    @staticmethod
    def _order(t: Optional[int], horizon: Optional[int]) -> int:
        if t is None:
            return -PTS_WRAP
        return _since(t, horizon) if horizon is not None else t

    def _close_range(self, end: int) -> None:
        self._dropping = False
        length = (end - self._drop_start) % PTS_WRAP
        cut = length if self._cutting else 0
        self._ranges.append((self._drop_start, end, cut))
        self._offset = (self._offset + cut) % PTS_WRAP
        self.taken_out += length
        start = self._elapsed(self._drop_start)
        if cut:
            self.log(
                f"Left out {_clock(length)} of pictures that can't be shown, "
                f"{_clock(start)} into the recording. On Twitch that's an ad break."
            )
        else:
            start -= self._offset
            self.log(
                f"Put an \"Ad Removed\" screen over pictures that can't be shown, from "
                f"{_player_clock(start)} to {_player_clock(start + length)} in the recording. "
                "On Twitch that's an ad break."
            )

    # -- the "Ad Removed" screen --------------------------------------

    @staticmethod
    def _delay_of(g: _Group) -> int:
        """How long a group's first picture waits to be shown, once read."""
        first = g.pictures[0]
        if first.pts is None or first.dts is None:
            return 0
        return max(0, _since(first.pts, first.dts))

    def _learn(self, g: _Group) -> None:
        """Remember what a passed group shows of the stream, for the next
        ad break to follow."""
        if g.settings is not None:
            self._good = g.settings
        self._delay = self._delay_of(g)
        if len(g.pictures) > 1 and g.start is not None and _since(g.last, g.start) > 0:
            self._frame = _since(g.last, g.start) / (len(g.pictures) - 1)
        if g.last is not None:
            self._good_end = round(g.last + self._frame) % PTS_WRAP
        for pes in g.pictures:
            p = pes.packets[0]
            if pes.dts is not None and p[3] & 0x20 and p[4] >= 7 and p[5] & 0x10:
                self._pcr_lead = max(0, _since(pes.dts, _read_pcr(p)))
                break

    def _next_block(self, block: int, start: int, at: int) -> Tuple[int, int]:
        """(number, start) of the block a keyframe at `at` goes into, after
        one that went into `block`. The segment muxer starts a new one
        with the first keyframe after each block_seconds, counted from
        when the first stream starts."""
        if not block:
            return 1, at
        early = max(_since(self._first or 0, t) for t in self._starts.values())
        if self._elapsed(at) + early - self._offset >= block * self.block_seconds * CLOCK:
            return block + 1, at
        return block, start

    def _lines(self, end: int, keys: List[int]) -> List[str]:
        """What the screen says, if the stream resumes at end, and keys are
        the keyframes until then with the stream's own first one."""
        whole = _player_clock(self._elapsed(end) - self._offset)
        block, start = self._block, self._block_start
        for at in keys if self.block_seconds else ():
            block, start = self._next_block(block, start, at)
        if block < 2:
            return ["Ad Removed", f"Stream resumes at {whole}"]
        return ["Ad Removed",
                f"Stream resumes at {_player_clock(_since(end, start))} in block {block:03d}",
                f"{whole} in the whole recording"]

    def _fill(self, end: int, resumes: Optional[bool]) -> bytes:
        """The screen and silence from where the last one got to until
        end. resumes is None if the stream doesn't resume there, or else
        whether it does with a keyframe."""
        assert self._good is not None and self._video is not None
        start, self._filled = self._filled, end
        length = _since(end, start)
        if length <= 0:
            return b""
        # At the stream's own frame rate, or a hair slower to fit exactly.
        # (Faster, and two pictures could round to the same time.)
        count = max(1, int(length / self._frame + 0.01))
        every = max(1, round(CARD_KEYFRAMES / self._frame))
        times = [(start + length * k // count) % PTS_WRAP for k in range(count)]
        lines = ["Ad Removed"]
        if resumes is not None:
            lines = self._lines(end, times[::every] + [end] * resumes)
        card = AdCard(*self._good, lines)
        sound = self._silent_until(end)
        out = bytearray()
        for k, pts in enumerate(times):
            while sound and _since(sound[0].pts, pts) <= 0:
                out += self._send(sound.pop(0))
            dts = (pts - self._delay) % PTS_WRAP
            if self._last_dts is not None and _since(dts, self._last_dts) <= 0:
                dts = (self._last_dts + 1) % PTS_WRAP
                if _since(dts, pts) > 0:
                    pts = dts
            pes = _Pes(self._video, pts, dts, made=True)
            pes.key = k % every == 0
            pcr = None
            if self._pcr_pid == self._video and self._pcr_lead is not None:
                pcr = dts - self._pcr_lead
            pes.packets = _packets(self._video, 0xE0, pts, dts, card.picture(pes.key),
                                   key=pes.key, pcr=pcr)
            out += self._send(pes)
        for pes in sound:
            out += self._send(pes)
        return bytes(out)

    def _silent_until(self, end: int) -> List[_Pes]:
        """Silence for each of the stream's sounds, up to end."""
        out = []
        for pid in self._last_sound:
            coming = self._sound.get(pid)
            if (coming is not None and coming.pts is not None
                    and _since(coming.pts, self._drop_start) < 0):
                continue  # the stream's own sound isn't all here yet
            silence = self._silence.get(pid) or self._start_silence(pid)
            if silence is not None:
                out += silence.until(pid, end)
        return out

    def _start_silence(self, pid: int) -> Optional[_Silence]:
        pts, packets = self._last_sound[pid]
        es = bytearray()
        for p in packets:
            start = 5 + p[4] if p[3] & 0x20 else 4
            if p[1] & 0x40:
                start += 9 + p[start + 8] if start + 8 < TS_PACKET else TS_PACKET
            es += p[start:]
        frames = adts_frames(bytes(es))
        made = silent_frame(frames[-1]) if frames else None
        if made is None:
            return None
        silence = _Silence(made[0], made[1], pts)
        silence.start = silence.at(len(frames))
        self._silence[pid] = silence
        return silence

    # -- giving back --------------------------------------------------

    def _shift(self, p: bytearray, offset: int) -> None:
        """Move a packet's PES times and clock back by offset ticks."""
        if not offset:
            return
        afc = (p[3] >> 4) & 3
        start = 4
        if afc & 2:
            length = p[4]
            if length >= 7 and p[5] & 0x10:  # PCR
                base = (_read_pcr(p) - offset) % PTS_WRAP
                p[6] = (base >> 25) & 0xFF
                p[7] = (base >> 17) & 0xFF
                p[8] = (base >> 9) & 0xFF
                p[9] = (base >> 1) & 0xFF
                p[10] = (p[10] & 0x7F) | (base & 1) << 7
            start += 1 + length
        if p[1] & 0x40 and afc & 1 and start + 9 <= TS_PACKET and p[start:start + 3] == b"\x00\x00\x01":
            flags = p[start + 7] >> 6
            if flags & 2:
                _write_ts(p, start + 9, _read_ts(p[start + 9:start + 14]) - offset)
            if flags == 3:
                _write_ts(p, start + 14, _read_ts(p[start + 14:start + 19]) - offset)

    def _sound_offset(self, pts: Optional[int]) -> Optional[int]:
        """How far to move sound at pts, or None to leave it out."""
        if pts is None:
            return self._offset
        offset = 0
        for a, b, cut in self._ranges:
            if 0 <= _since(pts, a) < _since(b, a):
                return None
            if _since(pts, b) >= 0:
                offset += cut
        if self._dropping and _since(pts, self._drop_start) >= 0:
            return None
        return offset

    def _send(self, pes: _Pes) -> bytes:
        """The packets of a kept picture or sound run, moved back by the
        time left out before it."""
        out = bytearray()
        offset: Optional[int] = self._offset
        if pes.pid == self._video:
            if pes.dts is not None:
                self._last_dts = pes.dts
            if pes.key and pes.pts is not None and self.block_seconds:
                self._block, self._block_start = self._next_block(
                    self._block, self._block_start, pes.pts)
        elif not pes.made:
            offset = self._sound_offset(pes.pts)
            if offset is None:
                return b""
            if pes.pid in self._aac and pes.pts is not None:
                # The stream's own sound is back after an ad: fill what's
                # left before it. Then the next silence follows on from it.
                silence = self._silence.pop(pes.pid, None)
                if silence is not None:
                    for run in silence.until(pes.pid, pes.pts):
                        out += self._send(run)
                self._last_sound[pes.pid] = (pes.pts, pes.packets)
        for p in pes.packets:
            self._shift(p, offset)
            out += self._out(p)
        pes.packets = []
        return bytes(out)

    def _take_sound(self, horizon: Optional[int], oldest: int = 0) -> List[_Pes]:
        """Take the held sound that plays before horizon (all of it if
        None), and at least the oldest runs."""
        taken, kept = [], []
        for k, pes in enumerate(self._held):
            if (horizon is None or k < oldest or pes.pts is None
                    or _since(pes.pts, horizon) < 0):
                taken.append(pes)
            else:
                kept.append(pes)
        self._held = kept
        return taken

    def _release(self, horizon: Optional[int], oldest: int = 0) -> bytes:
        out = bytearray()
        for pes in self._take_sound(horizon, oldest):
            out += self._send(pes)
        return bytes(out)


def clean_file(src: Path, dst: Path, log: Optional[Callable[[str], None]] = None,
               cancelled: Callable[[], bool] = lambda: False, block_seconds: int = 0) -> int:
    """Copy src to dst through a TsCleaner. Returns the 90 kHz ticks taken
    out (0: dst is the same as src)."""
    cleaner = TsCleaner(log, block_seconds)
    with open(src, "rb") as fin, open(dst, "wb") as fout:
        while True:
            if cancelled():
                raise InterruptedError
            chunk = fin.read(1 << 20)
            if not chunk:
                break
            fout.write(cleaner.feed(chunk))
        fout.write(cleaner.flush())
    return cleaner.taken_out
