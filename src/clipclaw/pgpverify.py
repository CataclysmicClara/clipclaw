"""Check OpenPGP signatures on yt-dlp's checksum files, without GnuPG.

yt-dlp signs SHA2-256SUMS with a detached OpenPGP signature
(SHA2-256SUMS.sig). Checking it proves the checksums came from yt-dlp's
signing key and not just from whoever controls the release page.

This handles exactly what yt-dlp publishes: a binary, version 4 signature
over a binary document, made with an RSA key and SHA-256 or SHA-512. Anything
else is refused. The key is pinned below, so a signature by any other key
fails.

The pinned key is yt-dlp's release signing key from
https://github.com/yt-dlp/yt-dlp/blob/master/public.key
("Simon Sawicki (yt-dlp signing key)"), fingerprint
AC0C BBE6 848D 6A87 3464 AF4E 57CF 6593 3B5A 7581. If yt-dlp ever rotates
its key, update checks for yt-dlp fail with a clear message until ClipClaw
ships the new key. tests/test_pgpverify.py recomputes the fingerprint from
these numbers, so a typo here can't slip through.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Dict, Tuple


@dataclass(frozen=True)
class RsaKey:
    name: str
    created: int  # key creation time, part of the fingerprint
    n: int
    e: int

    def v4_body(self) -> bytes:
        def mpi(x: int) -> bytes:
            raw = x.to_bytes((x.bit_length() + 7) // 8, "big")
            return x.bit_length().to_bytes(2, "big") + raw

        return bytes([4]) + self.created.to_bytes(4, "big") + bytes([1]) + mpi(self.n) + mpi(self.e)

    @property
    def fingerprint(self) -> str:
        body = self.v4_body()
        return hashlib.sha1(b"\x99" + len(body).to_bytes(2, "big") + body).hexdigest().upper()

    @property
    def key_id(self) -> str:
        return self.fingerprint[-16:]


YTDLP_KEY = RsaKey(
    name="yt-dlp signing key",
    created=1677455406,
    n=int(
    "f4ac5f738c63c0b74b6196de42d5e6f371c0155fb35bd6ff9ea908e4f9611975"
    "31135428375803399e002b947766fdf66acd480efa9018ac1eb418a7a0edf7d4"
    "0dff92d1714a11975e44b61e01aaaa2a14a26d56a50e3bce04ecedbb75bad3b1"
    "cb113400a80ef04cfb88b765aa9a92fad0d21ccabdbb2f1aa681d37798dbd9da"
    "22cef9b3f49ca47f0be3e013d1f8cadcb00dad76cccc7a3e66429d538e3aee97"
    "644166754c71750f5f143a9df4b701298d8b0ce712628d6c698d185a26561edc"
    "d5a19bb590ece39d2e458eaff204724b2260c7ee93711e6eecfcf9dababa6640"
    "5b4316bba4b7eda58439e9294986aff23fdc81ea1ff5fef673e84b8ba2a90e47"
    "a5b941f012bee167e96a2120ef92e7bee38f7d920f298c976bfd00ed0a233308"
    "0eac3f3ca334fe54290a92427e8a35d9ee01cd8e670169474a2bb7c320439823"
    "adcbc9ce905a41904e28057df4945d61c308ef5a5cd84fdde8ea15680632d094"
    "b2b6e4709916b9663bab9011cbfd391db48cdcae0353d7aab67c66895d5643c9"
    "d7b88f49809411be1e4f4e49f2e4bb71ab3726aaf58ef538c705baecd7804f10"
    "ef5f717c4a2ff08505bcd70d2bef02002b76aaa53289dc43fca271395f2faab3"
    "27c10a162a96d7840c4dd027e92bae653a1d5c24e2227c284fb5a38ee14f28a7"
    "6f7c7d463f86e7a9dcd39f32f10920c812d7f27cfb085fef4623b26493fcd98d"
        ,
        16,
    ),
    e=65537,
)
YTDLP_FINGERPRINT = "AC0CBBE6848D6A873464AF4E57CF65933B5A7581"

# OpenPGP hash algorithm IDs -> (hashlib name, DER DigestInfo prefix)
_HASHES: Dict[int, Tuple[str, bytes]] = {
    8: ("sha256", bytes.fromhex("3031300d060960864801650304020105000420")),
    10: ("sha512", bytes.fromhex("3051300d060960864801650304020305000440")),
}


class SignatureError(Exception):
    pass


def _read_packet(data: bytes) -> Tuple[int, bytes]:
    """Return (tag, body) of the first packet. Handles both header formats."""
    if not data or not data[0] & 0x80:
        raise SignatureError("not an OpenPGP signature")
    first = data[0]
    if first & 0x40:  # new format
        tag = first & 0x3F
        o = data[1]
        if o < 192:
            length, start = o, 2
        elif o < 224:
            length, start = ((o - 192) << 8) + data[2] + 192, 3
        elif o == 255:
            length, start = int.from_bytes(data[2:6], "big"), 6
        else:
            raise SignatureError("partial-length packets aren't supported")
    else:  # old format
        tag = (first >> 2) & 0x0F
        size = {0: 1, 1: 2, 2: 4}.get(first & 3)
        if size is None:
            raise SignatureError("indeterminate-length packets aren't supported")
        length, start = int.from_bytes(data[1 : 1 + size], "big"), 1 + size
    body = data[start : start + length]
    if len(body) != length:
        raise SignatureError("signature is truncated")
    return tag, body


def _subpackets(raw: bytes):
    i = 0
    while i < len(raw):
        o = raw[i]
        if o < 192:
            length, i = o, i + 1
        elif o < 255:
            length, i = ((o - 192) << 8) + raw[i + 1] + 192, i + 2
        else:
            length, i = int.from_bytes(raw[i + 1 : i + 5], "big"), i + 5
        if length < 1 or i + length > len(raw):
            raise SignatureError("bad signature subpacket")
        yield raw[i] & 0x7F, raw[i + 1 : i + length]
        i += length


def verify_detached(data: bytes, signature: bytes, key: RsaKey = YTDLP_KEY) -> None:
    """Raise SignatureError unless signature is a valid signature of data by key."""
    tag, body = _read_packet(signature)
    if tag != 2:
        raise SignatureError("not a signature packet")
    if len(body) < 6 or body[0] != 4:
        raise SignatureError("only version 4 signatures are supported")
    sig_type, pk_algo, hash_algo = body[1], body[2], body[3]
    if sig_type != 0x00:
        raise SignatureError(f"unexpected signature type {sig_type:#x}")
    if pk_algo not in (1, 3):  # RSA (sign-only 3 is legacy but identical)
        raise SignatureError("not an RSA signature")
    if hash_algo not in _HASHES:
        raise SignatureError(f"unsupported hash algorithm {hash_algo}")
    hashed_len = int.from_bytes(body[4:6], "big")
    hashed_end = 6 + hashed_len
    unhashed_len = int.from_bytes(body[hashed_end : hashed_end + 2], "big")
    rest = hashed_end + 2 + unhashed_len
    if len(body) < rest + 4:
        raise SignatureError("signature is truncated")

    # Who signed? Prefer the issuer fingerprint (hashed), then the issuer key ID.
    issuers = set()
    for kind, value in _subpackets(body[6:hashed_end]):
        if kind == 33 and len(value) == 21:
            issuers.add(value[1:].hex().upper())
        elif kind == 16:
            issuers.add(value.hex().upper())
    for kind, value in _subpackets(body[hashed_end + 2 : rest]):
        if kind == 16:
            issuers.add(value.hex().upper())
    if issuers and not issuers & {key.fingerprint, key.key_id}:
        raise SignatureError(
            "signed by an unknown key (" + ", ".join(sorted(issuers)) + "). "
            "yt-dlp may have changed its signing key; update ClipClaw."
        )

    name, prefix = _HASHES[hash_algo]
    trailer = body[:hashed_end]
    h = hashlib.new(name)
    h.update(data)
    h.update(trailer)
    h.update(b"\x04\xff" + len(trailer).to_bytes(4, "big"))
    digest = h.digest()
    if digest[:2] != body[rest : rest + 2]:
        raise SignatureError("signature doesn't match the file")

    bits = int.from_bytes(body[rest + 2 : rest + 4], "big")
    s = int.from_bytes(body[rest + 4 : rest + 4 + (bits + 7) // 8], "big")
    if not 0 < s < key.n:
        raise SignatureError("bad signature value")
    k = (key.n.bit_length() + 7) // 8
    em = pow(s, key.e, key.n).to_bytes(k, "big")
    tail = prefix + digest
    expected = b"\x00\x01" + b"\xff" * (k - len(tail) - 3) + b"\x00" + tail
    if em != expected:
        raise SignatureError("signature doesn't match the file")
