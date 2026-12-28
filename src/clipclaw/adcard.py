"""The "Ad Removed" screen that stands in for an ad break in a recording.

tsclean takes the ad pictures that can't be shown out of a live recording.
To keep the recording's time right, something has to play for as long as
the ad did: a black picture with "Ad Removed" in white, and silence. Under
the words is the time the stream resumes, to jump to.

A recording is saved without re-encoding, and an MP4 holds one set of
H.264 settings (the SPS and PPS) for the whole file. Pictures from another
encoder would bring their own, and many players and editors stop at such a
change. So AdCard writes the pictures itself, with the stream's own SPS
and PPS. It needs very little of H.264 for that:

- a keyframe, where each 16x16 block is either stored as plain samples
  (I_PCM: the edges of the letters) or copied from the block above it or
  to its left (Intra 16x16 with nothing added: everything else),
- after it, pictures that say "the same as the last one" (every block
  skipped), which take a few dozen bytes each.

Both of H.264's ways to write that down are here, CAVLC and CABAC, since
the PPS says which one a stream uses. Section numbers are those of the
H.264 standard (ITU-T H.264).
"""

from __future__ import annotations

import functools
import re
import struct
import zlib
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

LETTERS_PNG = Path(__file__).with_name("assets") / "ad-removed.png"
# How much of the picture's width "Ad Removed" takes, on a wide picture and
# on a tall one, and the most pixels.
WORDS_SHARE, TALL_SHARE = 0.45, 0.65
WORDS_MOST = 1200
# The size of the lines under it, against its own.
SMALL = 0.42

VERTICAL, HORIZONTAL, PCM = 0, 1, 2

# Table 9-44: the range of the less likely bin, by state and range.
_RANGE_LPS = bytes((
    128, 176, 208, 240, 128, 167, 197, 227, 128, 158, 187, 216, 123, 150, 178, 205,
    116, 142, 169, 195, 111, 135, 160, 185, 105, 128, 152, 175, 100, 122, 144, 166,
    95, 116, 137, 158, 90, 110, 130, 150, 85, 104, 123, 142, 81, 99, 117, 135,
    77, 94, 111, 128, 73, 89, 105, 122, 69, 85, 100, 116, 66, 80, 95, 110,
    62, 76, 90, 104, 59, 72, 86, 99, 56, 69, 81, 94, 53, 65, 77, 89,
    51, 62, 73, 85, 48, 59, 69, 80, 46, 56, 66, 76, 43, 53, 63, 72,
    41, 50, 59, 69, 39, 48, 56, 65, 37, 45, 54, 62, 35, 43, 51, 59,
    33, 41, 48, 56, 32, 39, 46, 53, 30, 37, 43, 50, 29, 35, 41, 48,
    27, 33, 39, 45, 26, 31, 37, 43, 24, 30, 35, 41, 23, 28, 33, 39,
    22, 27, 32, 37, 21, 26, 30, 35, 20, 24, 29, 33, 19, 23, 27, 31,
    18, 22, 26, 30, 17, 21, 25, 28, 16, 20, 23, 27, 15, 19, 22, 25,
    14, 18, 21, 24, 14, 17, 20, 23, 13, 16, 19, 22, 12, 15, 18, 21,
    12, 14, 17, 20, 11, 14, 16, 19, 11, 13, 15, 18, 10, 12, 15, 17,
    10, 12, 14, 16, 9, 11, 13, 15, 9, 11, 12, 14, 8, 10, 12, 14,
    8, 9, 11, 13, 7, 9, 11, 12, 7, 9, 10, 12, 7, 8, 10, 11,
    6, 8, 9, 11, 6, 7, 9, 10, 6, 7, 8, 9, 2, 2, 2, 2,
))
# Table 9-45: the state after the less likely bin.
_NEXT_LPS = bytes((
    0, 0, 1, 2, 2, 4, 4, 5, 6, 7, 8, 9, 9, 11, 11, 12, 13, 13, 15, 15, 16, 16,
    18, 18, 19, 19, 21, 21, 22, 22, 23, 24, 24, 25, 26, 26, 27, 27, 28, 29, 29,
    30, 30, 30, 31, 32, 32, 33, 33, 33, 34, 34, 35, 35, 35, 36, 36, 36, 37, 37,
    37, 38, 38, 63,
))
# Tables 9-12 to 9-24: how the contexts used here start out (m, n). The
# skip flag's (11) is for cabac_init_idc 0, the others are for I slices.
_CONTEXTS = {
    3: (20, -15), 4: (2, 54), 5: (3, 74),  # mb_type
    6: (-28, 127), 7: (-23, 104), 9: (-1, 54), 10: (7, 51),
    11: (23, 33),  # mb_skip_flag
    60: (0, 41),  # mb_qp_delta
    64: (-9, 83),  # intra_chroma_pred_mode
    85: (-17, 123), 86: (-12, 115), 87: (-16, 122), 88: (-11, 115),  # coded_block_flag
}


class _Writer:
    """Writes bits, and H.264's Exp-Golomb numbers."""

    def __init__(self) -> None:
        self.out = bytearray()
        self._byte = 0
        self._n = 0

    def u(self, value: int, bits: int) -> None:
        for k in range(bits - 1, -1, -1):
            self._byte = self._byte << 1 | (value >> k) & 1
            self._n += 1
            if self._n == 8:
                self.out.append(self._byte)
                self._byte = self._n = 0

    def ue(self, value: int) -> None:
        self.u(value + 1, 2 * (value + 1).bit_length() - 1)

    def align(self, bit: int) -> None:
        while self._n:
            self.u(bit, 1)

    def samples(self, data: bytes) -> None:
        assert self._n == 0
        self.out += data


class _Cabac:
    """The arithmetic encoder of section 9.3.4."""

    def __init__(self, w: _Writer, qp: int):
        self.w = w
        self.states = {}
        for ctx, (m, n) in _CONTEXTS.items():
            pre = min(126, max(1, (m * min(51, max(0, qp)) >> 4) + n))
            self.states[ctx] = (63 - pre, 0) if pre <= 63 else (pre - 64, 1)
        self.start()

    def start(self) -> None:
        self.low, self.range = 0, 510
        self._first, self._waiting = True, 0

    def _put(self, bit: int) -> None:
        if self._first:
            self._first = False
        else:
            self.w.u(bit, 1)
        while self._waiting:
            self.w.u(1 - bit, 1)
            self._waiting -= 1

    def _renorm(self) -> None:
        while self.range < 256:
            if self.low < 256:
                self._put(0)
            elif self.low >= 512:
                self.low -= 512
                self._put(1)
            else:
                self.low -= 256
                self._waiting += 1
            self.range <<= 1
            self.low <<= 1

    def bin(self, ctx: int, value: int) -> None:
        state, likely = self.states[ctx]
        lps = _RANGE_LPS[state * 4 + (self.range >> 6 & 3)]
        self.range -= lps
        if value != likely:
            self.low += self.range
            self.range = lps
            if state == 0:
                likely = 1 - likely
            state = _NEXT_LPS[state]
        elif state < 62:
            state += 1
        self.states[ctx] = (state, likely)
        self._renorm()

    def terminate(self, value: int) -> None:
        """end_of_slice_flag, or the bin that says I_PCM. After a 1 the
        encoder is flushed, and its last bit is the slice's stop bit."""
        self.range -= 2
        if not value:
            self._renorm()
            return
        self.low += self.range
        self.range = 2
        self._renorm()
        self._put(self.low >> 9 & 1)
        self.w.u((self.low >> 7 & 3) | 1, 2)


def _nal(header: int, payload: bytes) -> bytes:
    """An Annex B NAL, with its emulation prevention bytes."""
    return (b"\x00\x00\x00\x01" + bytes([header])
            + re.sub(rb"\x00\x00(?=[\x00-\x03])", b"\x00\x00\x03", payload))


@functools.lru_cache(maxsize=1)
def _letters() -> Dict[str, List[bytes]]:
    """Each letter in ad-removed.png as rows of grey pixels. It only reads
    what scripts/make_ad_removed.py writes: 8-bit greyscale, not
    interlaced."""
    png = LETTERS_PNG.read_bytes()
    w, h, depth, colour, _, _, interlace = struct.unpack(">IIBBBBB", png[16:29])
    if (depth, colour, interlace) != (8, 0, 0):
        raise ValueError("ad-removed.png isn't 8-bit greyscale")
    packed, where = b"", ""
    at = 8
    while at < len(png):
        size = struct.unpack(">I", png[at:at + 4])[0]
        kind, data = png[at + 4:at + 8], png[at + 8:at + 8 + size]
        if kind == b"IDAT":
            packed += data
        elif kind == b"tEXt" and data.startswith(b"letters\0"):
            where = data[8:].decode("latin-1")
        at += 12 + size
    raw = zlib.decompress(packed)
    rows = []
    above = bytes(w)
    for y in range(h):
        kind = raw[y * (w + 1)]
        row = bytearray(raw[y * (w + 1) + 1:(y + 1) * (w + 1)])
        for x in range(w) if kind else ():
            a = row[x - 1] if x else 0
            b, c = above[x], above[x - 1] if x else 0
            if kind == 1:
                add = a
            elif kind == 2:
                add = b
            elif kind == 3:
                add = (a + b) // 2
            else:
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                add = a if pa <= pb and pa <= pc else b if pb <= pc else c
            row[x] = (row[x] + add) & 0xFF
        rows.append(bytes(row))
        above = row
    return {c: [row[int(x):int(x) + int(n)] for row in rows]
            for c, x, n in re.findall(r"(.)(\d+),(\d+)(?: |$)", where)}


def _shrink(line: Sequence[float], size: int) -> List[float]:
    """line resampled to size values, each the average of what it covers."""
    total = [0.0]
    for v in line:
        total.append(total[-1] + v)

    def upto(x: float) -> float:
        k = min(int(x), len(line) - 1)
        return total[k] + (x - k) * line[k]

    step = len(line) / size
    marks = [upto(k * step) for k in range(size + 1)]
    return [(b - a) / step for a, b in zip(marks, marks[1:])]


def can_write(sps: dict, pps: dict) -> bool:
    """Whether AdCard can write pictures with these settings, as tsclean
    reads them: 8-bit 4:2:0 without MBAFF, which is what streams use."""
    if (sps["chroma"] != 1 or sps["qp_offset"] or sps["chroma_depth"] or sps["poc_type"] == 1
            or not sps["max_refs"] or "crop" not in sps or sps["mbaff"] or pps["slice_groups"]):
        return False
    try:
        return bool(_letters())
    except (OSError, ValueError, struct.error, zlib.error):
        return False


class AdCard:
    """Writes the pictures of an "Ad Removed" screen with a stream's own
    SPS and PPS, given as NALs and as tsclean reads them (see can_write).
    The first line is big, and the others go under it."""

    def __init__(self, sps_nal: bytes, pps_nal: bytes, sps: dict, pps: dict, lines: Sequence[str]):
        self.sps, self.pps = sps, pps
        self._settings = b"\x00\x00\x00\x01" + sps_nal + b"\x00\x00\x00\x01" + pps_nal
        self._idr_id = 0
        self._count = 0  # pictures since the keyframe
        self.width = sps["mb_width"] * 16
        self.height = sps["mbs"] // sps["mb_width"] * 16
        self._luma = self._draw(lines)
        self._key_blocks = self._write_key_blocks()
        self._skip_blocks = self._write_skip_blocks()

    # -- the picture --------------------------------------------------

    def _draw(self, lines: Sequence[str]) -> bytes:
        """The picture's brightness, a byte a pixel."""
        # Players show 16 as black and 235 as white, unless the stream
        # says it uses the full range. 0 isn't allowed in stored samples.
        black, white = (1, 254) if self.sps.get("full_range") else (16, 235)
        left, right, top, bottom = self.sps["crop"]
        seen_w, seen_h = self.width - left - right, self.height - top - bottom
        luma = bytearray([black]) * (self.width * self.height)
        letters = _letters()
        drawn = [[b"".join(rows) for rows in zip(*(letters[c] for c in line))] for line in lines]
        share = WORDS_SHARE if seen_w >= seen_h else TALL_SHARE
        scale = min(seen_w * share, WORDS_MOST) / len(drawn[0][0])
        scales = [scale] + [scale * SMALL] * (len(lines) - 1)
        # On an odd shape of picture, shrink it all to fit.
        fit = min(1.0, 0.9 * seen_h / sum(len(d) * s for d, s in zip(drawn, scales)),
                  *(0.95 * seen_w / (len(d[0]) * s) for d, s in zip(drawn, scales)))
        sizes = [(max(1, round(len(d[0]) * s * fit)), max(1, round(len(d) * s * fit)))
                 for d, s in zip(drawn, scales)]
        y0 = top + max(0, seen_h - sum(h for _, h in sizes)) // 2
        for grey, (w, h) in zip(drawn, sizes):
            columns = [_shrink(c, h) for c in zip(*(_shrink(row, w) for row in grey))]
            x0 = left + (seen_w - w) // 2
            for row in zip(*columns):
                at = y0 * self.width + x0
                luma[at:at + w] = bytes(black + round(v * (white - black) / 255) for v in row)
                y0 += 1
        return bytes(luma)

    def _plan(self) -> List[Tuple[int, bytes]]:
        """How each 16x16 block is written, with its samples if stored."""
        w, luma = self.width, self._luma
        plan = []
        for y in range(0, self.height, 16):
            for x in range(0, w, 16):
                at = y * w + x
                rows = [luma[at + r * w:at + r * w + 16] for r in range(16)]
                flat = rows[0][:1] * 16
                if all(r == flat for r in rows):
                    if y and luma[at - w:at - w + 16] == flat:
                        plan.append((VERTICAL, b""))
                        continue
                    if x and luma[at - 1:at - 1 + 16 * w:w] == flat:
                        plan.append((HORIZONTAL, b""))
                        continue
                plan.append((PCM, b"".join(rows) + b"\x80" * 128))
        return plan

    def _write_key_blocks(self) -> bytes:
        """The keyframe's slice data, from the first byte boundary on. The
        first block has nothing to copy, so it's always stored, and what
        comes before its samples is written with the header."""
        across = self.sps["mb_width"]
        plan = self._plan()
        w = _Writer()
        if self.pps["cabac"]:
            c = _Cabac(w, self.pps["init_qp"])
            for k, (how, samples) in enumerate(plan):
                left = plan[k - 1][0] if k % across else None
                above = plan[k - across][0] if k >= across else None
                c.bin(3 + (left is not None) + (above is not None), 1)  # not Intra NxN
                c.terminate(how == PCM)
                if how == PCM:
                    w.align(0)
                    w.samples(samples)
                    c.start()
                else:
                    c.bin(6, 0)  # nothing added to the brightness
                    c.bin(7, 0)  # nor to the colour
                    c.bin(9, how >> 1)
                    c.bin(10, how & 1)
                    c.bin(64, 0)  # colour from the average of its neighbours
                    c.bin(60, 0)  # the same quantiser
                    # No DC levels. Stored blocks and the edge count as
                    # having some (9.3.3.1.1.9).
                    c.bin(85 + (left in (None, PCM)) + 2 * (above in (None, PCM)), 0)
                c.terminate(k == len(plan) - 1)
        else:
            for k, (how, samples) in enumerate(plan):
                if how == PCM:
                    if k:
                        w.ue(25)
                        w.align(0)
                    w.samples(samples)
                    continue
                w.ue(1 + how)
                w.ue(0)  # colour from the average of its neighbours
                w.ue(0)  # the same quantiser
                # coeff_token for no DC levels (table 9-5): its form goes by
                # how many the neighbours have, 16 for a stored block.
                near = []
                if k % across:
                    near.append(16 if plan[k - 1][0] == PCM else 0)
                if k >= across:
                    near.append(16 if plan[k - across][0] == PCM else 0)
                if sum(near) / len(near) >= 8:
                    w.u(0b000011, 6)
                else:
                    w.u(1, 1)
            w.u(1, 1)  # stop bit
        w.align(0)
        return bytes(w.out)

    def _write_skip_blocks(self) -> bytes:
        """The slice data of a picture that's the same as the last one."""
        if not self.pps["cabac"]:
            return b""  # one number, written with the header
        w = _Writer()
        c = _Cabac(w, self.pps["init_qp"])
        for k in range(self.sps["mbs"]):
            c.bin(11, 1)
            c.terminate(k == self.sps["mbs"] - 1)
        w.align(0)
        return bytes(w.out)

    # -- pictures out -------------------------------------------------

    def picture(self, key: bool) -> bytes:
        """The next picture, as Annex B bytes: a keyframe, or the last
        picture again."""
        sps, pps = self.sps, self.pps
        if key:
            self._count = 0
            # Keyframes next to each other must have different ids.
            self._idr_id = self._idr_id % 1000 + 1
        else:
            self._count += 1
        w = _Writer()
        w.ue(0)  # first_mb_in_slice
        w.ue(7 if key else 5)  # slice_type: only I, or only P, in the picture
        w.ue(pps["id"])
        w.u(self._count % (1 << sps["log2_frame_num"]), sps["log2_frame_num"])
        if not sps["frame_mbs_only"]:
            w.u(0, 1)  # field_pic_flag
        if key:
            w.ue(self._idr_id)
        if sps["poc_type"] == 0:
            w.u(2 * self._count % (1 << sps["log2_poc_lsb"]), sps["log2_poc_lsb"])
            if pps["bottom_poc"]:
                w.ue(0)
        if pps["redundant"]:
            w.ue(0)
        if not key:
            w.u(1, 1)  # one reference picture, whatever the PPS says
            w.ue(0)
            w.u(0, 1)  # in the usual order
            if pps["weighted"]:
                w.ue(0)
                w.ue(0)
                w.u(0, 2)  # with no weights
        w.u(0, 2 if key else 1)  # dec_ref_pic_marking: nothing special
        if pps["cabac"] and not key:
            w.ue(0)  # cabac_init_idc
        w.ue(0)  # slice_qp_delta
        if pps["deblocking"]:
            w.ue(1)  # off
        if pps["cabac"]:
            w.align(1)
        elif key:
            w.ue(25)  # the first block is stored
            w.align(0)
        else:
            w.ue(sps["mbs"])  # mb_skip_run
            w.u(1, 1)  # stop bit
            w.align(0)
        out = b"\x00\x00\x00\x01\x09\xf0"  # access unit delimiter
        if key:
            out += self._settings
        return out + _nal(0x65 if key else 0x61,
                          bytes(w.out) + (self._key_blocks if key else self._skip_blocks))


# -- silence ----------------------------------------------------------

AAC_RATES = (96000, 88200, 64000, 48000, 44100, 32000, 24000, 22050, 16000, 12000, 11025, 8000, 7350)
AAC_SAMPLES = 1024  # in a frame
# The elements of a frame by channel_configuration: a single channel (0),
# a pair (1) or the bass channel (3).
_ELEMENTS = {1: (0,), 2: (1,), 3: (0, 1), 4: (0, 1, 0), 5: (0, 1, 1), 6: (0, 1, 1, 3), 7: (0, 1, 1, 1, 3)}


def adts_frames(es: bytes) -> List[bytes]:
    """The 7-byte header of each AAC frame in es."""
    out = []
    at = 0
    while at + 7 <= len(es) and es[at] == 0xFF and es[at + 1] & 0xF6 == 0xF0:
        size = (es[at + 3] & 3) << 11 | es[at + 4] << 3 | es[at + 5] >> 5
        if size < 7:
            break
        out.append(es[at:at + 7])
        at += size
    return out


def silent_frame(like: bytes) -> Optional[Tuple[bytes, int]]:
    """(a silent AAC frame, its samples a second) to follow the frame with
    this ADTS header, or None if it's a kind that isn't handled."""
    rate = like[2] >> 2 & 15
    channels = (like[2] & 1) << 2 | like[3] >> 6
    if like[2] >> 6 != 1 or rate >= len(AAC_RATES) or channels not in _ELEMENTS:
        return None  # not AAC-LC, or channels listed in the frame itself
    w = _Writer()
    seen = {0: 0, 1: 0, 3: 0}
    for kind in _ELEMENTS[channels]:
        w.u(kind, 3)
        w.u(seen[kind], 4)
        seen[kind] += 1
        ics_info = (0, 11)  # one long window with no bands in it
        if kind == 1:
            w.u(1, 1)  # one ics_info for both channels
            w.u(*ics_info)
            w.u(0, 2)
        for _ in range(2 if kind == 1 else 1):
            w.u(0, 8)  # global_gain
            if kind != 1:
                w.u(*ics_info)
            w.u(0, 3)  # no pulses, no noise shaping, no gain control
    w.u(7, 3)  # the end
    w.align(0)
    size = 7 + len(w.out)
    head = bytes((0xFF, like[1] | 1, like[2], like[3] & 0xF0 | size >> 11,
                  size >> 3 & 0xFF, (size & 7) << 5 | 0x1F, 0xFC))
    return head + bytes(w.out), AAC_RATES[rate]
