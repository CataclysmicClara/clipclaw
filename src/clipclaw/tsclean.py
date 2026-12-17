"""Leave out the H.264 pictures in an MPEG-TS recording that can't be shown.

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
decoder would, and leaves out each picture group (a keyframe and the
pictures up to the next one) that fails, with the sound that plays over
it. It then moves everything after it forward by the time it left out, so
the recording carries on without a gap. That cuts the ad break out.

It only leaves out a group whose settings have already worked for an
earlier group in the same recording, so a stream it can't read is saved as
it comes rather than lost.

It works on the bytes as they arrive, so it sits between yt-dlp and the
block saver, and clean_file() runs it over a whole recording.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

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

H264_STREAM_TYPE = 0x1B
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
    f = {"chroma": 1, "separate": False, "qp_offset": 0}
    if profile in HIGH_PROFILES:
        f["chroma"] = b.ue()
        if f["chroma"] == 3:
            f["separate"] = bool(b.u(1))
        f["qp_offset"] = 6 * b.ue()  # bit depth, luma
        b.ue()  # bit depth, chroma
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
    b.ue()  # max_num_ref_frames
    f["gaps"] = bool(b.u(1))
    width = b.ue() + 1
    height = b.ue() + 1
    f["frame_mbs_only"] = bool(b.u(1))
    f["mbs"] = width * height * (1 if f["frame_mbs_only"] else 2)
    return sps_id, f


def parse_pps(nal: bytes) -> Tuple[int, dict]:
    """(pps id, the fields a slice header needs) from a PPS NAL."""
    b = _Bits(_rbsp(nal[1:]))
    pps_id = b.ue()
    f = {"sps": b.ue()}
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


def _since(t: int, base: int) -> int:
    """Ticks from base to t, negative if t is before it, across the wrap."""
    return (t - base + PTS_WRAP // 2) % PTS_WRAP - PTS_WRAP // 2


def _clock(ticks: int) -> str:
    s = max(0, round(ticks / CLOCK))
    h, m, s = s // 3600, s // 60 % 60, s % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


class _Pes:
    """One PES (a picture, or a run of sound) and its TS packets."""

    def __init__(self, pid: int, pts: Optional[int], dts: Optional[int]):
        self.pid = pid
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

    @property
    def failed(self) -> bool:
        return self.key_bad or (self.checked > 0 and self.bad >= BAD_SHARE * self.checked)


class TsCleaner:
    """Takes MPEG-TS bytes with feed() and gives them back without the
    picture groups whose headers can't be read with the stream's own
    settings, nor the sound over them, closing up the gap they leave.
    Anything it can't make sense of passes through as it is."""

    def __init__(self, log: Optional[Callable[[str], None]] = None):
        self.log = log or (lambda m: None)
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
        self._dropping = False
        self._drop_start = 0
        self._drop_end = 0
        self._ranges: List[Tuple[int, int]] = []  # left out: [start, end)
        self._offset = 0
        self.left_out = 0  # 90 kHz ticks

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
            self._close_range(self._drop_end)
        self._held.extend(self._sound.values())
        self._sound = {}
        out += self._release(None)
        out += self._rest
        self._rest = b""
        return bytes(out)

    @property
    def ranges(self) -> List[Tuple[float, float]]:
        """What was left out, in seconds from the first picture."""
        base = self._first or 0
        return [(_since(a, base) / CLOCK, _since(b, base) / CLOCK) for a, b in self._ranges]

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
            j = 12 + info
            while j + 5 <= 3 + length - 4:
                if q[j] == H264_STREAM_TYPE:
                    self._video = ((q[j + 1] & 0x1F) << 8) | q[j + 2]
                    return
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

    def _read_picture(self, pes: _Pes) -> Tuple[bool, Optional[tuple], bytes]:
        """(is a keyframe, what its first slice header reads as, the SPS
        bytes it was read with). The reading is None if the header is
        impossible, () if it couldn't be checked, or (frame_num, is a
        reference, resets frame numbers, frame numbers wrap at,
        gaps allowed)."""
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
            elif kind in (1, 5):
                idr = kind == 5
                try:
                    b = _Bits(_rbsp(nal[1:32]))
                    b.ue()
                    b.ue()
                    pps = self._pps.get(b.ue())
                except (IndexError, ValueError):
                    return idr, (), b""
                if pps is None or pps["slice_groups"] or pps["sps"] not in self._sps:
                    return idr, (), b""
                sps = self._sps[pps["sps"]]
                raw = self._sps_raw[pps["sps"]]
                try:
                    got = read_slice(nal, sps, pps, complete=whole)
                except _Unknown:
                    return idr, (), raw
                if got is None:
                    return idr, None, raw
                return idr, got + (1 << sps["log2_frame_num"], sps["gaps"]), raw
        return False, (), b""

    def _picture_done(self, pes: _Pes) -> bytes:
        """Check a picture that has all come in, and put it in its group."""
        idr, got, raw = self._read_picture(pes)
        pes.es = bytearray()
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
            g.sps.add(raw)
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
        if drop:
            if not self._dropping:
                self._dropping = True
                self._drop_start = g.start
            self._drop_end = g.last
        else:
            if not g.failed:
                self._passed |= g.sps
            if self._dropping and g.start is not None:
                self._close_range(g.start)
        items: List[Tuple[int, int, _Pes]] = []
        if not drop:
            for k, pes in enumerate(g.pictures):
                items.append((self._order(pes.dts, horizon), k, pes))
        out = bytearray()
        sound = self._take_sound(horizon)
        for k, pes in enumerate(sound):
            items.append((self._order(pes.pts, horizon), len(g.pictures) + k, pes))
        items.sort(key=lambda t: (t[0], t[1]))
        for _, _, pes in items:
            out += self._send(pes)
        return bytes(out)

    @staticmethod
    def _order(t: Optional[int], horizon: Optional[int]) -> int:
        if t is None:
            return -PTS_WRAP
        return _since(t, horizon) if horizon is not None else t

    def _close_range(self, end: int) -> None:
        self._dropping = False
        length = (end - self._drop_start) % PTS_WRAP
        self._ranges.append((self._drop_start, end))
        self._offset = (self._offset + length) % PTS_WRAP
        self.left_out += length
        base = self._first if self._first is not None else self._drop_start
        self.log(
            f"Left out {_clock(length)} of pictures that can't be shown, "
            f"{_clock((self._drop_start - base) % PTS_WRAP)} into the recording. "
            "On Twitch that's an ad break."
        )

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
                base = p[6] << 25 | p[7] << 17 | p[8] << 9 | p[9] << 1 | p[10] >> 7
                base = (base - offset) % PTS_WRAP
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
        for a, b in self._ranges:
            if 0 <= _since(pts, a) < _since(b, a):
                return None
            if _since(pts, b) >= 0:
                offset += (b - a) % PTS_WRAP
        if self._dropping and _since(pts, self._drop_start) >= 0:
            return None
        return offset

    def _send(self, pes: _Pes) -> bytes:
        """The packets of a kept picture or sound run, moved back by the
        time left out before it."""
        if pes.pid == self._video:
            offset: Optional[int] = self._offset
        else:
            offset = self._sound_offset(pes.pts)
            if offset is None:
                return b""
        out = bytearray()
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
               cancelled: Callable[[], bool] = lambda: False) -> int:
    """Copy src to dst through a TsCleaner. Returns the 90 kHz ticks left
    out (0: dst is the same as src)."""
    cleaner = TsCleaner(log)
    with open(src, "rb") as fin, open(dst, "wb") as fout:
        while True:
            if cancelled():
                raise InterruptedError
            chunk = fin.read(1 << 20)
            if not chunk:
                break
            fout.write(cleaner.feed(chunk))
        fout.write(cleaner.flush())
    return cleaner.left_out
