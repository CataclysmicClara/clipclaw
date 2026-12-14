from pathlib import Path

import pytest

from clipclaw import pgpverify, tools

FIXTURES = Path(__file__).parent / "fixtures"
SUMS = (FIXTURES / "ytdlp-SHA2-256SUMS").read_bytes()
SIG = (FIXTURES / "ytdlp-SHA2-256SUMS.sig").read_bytes()


def test_pinned_key_matches_published_fingerprint():
    # Recomputed from n, e and the creation time, so a typo in the pinned
    # numbers fails here.
    assert pgpverify.YTDLP_KEY.fingerprint == pgpverify.YTDLP_FINGERPRINT
    assert pgpverify.YTDLP_KEY.n.bit_length() == 4096


def test_real_ytdlp_signature_verifies():
    pgpverify.verify_detached(SUMS, SIG)


def test_changed_checksum_file_is_refused():
    with pytest.raises(pgpverify.SignatureError):
        pgpverify.verify_detached(SUMS.replace(b"yt-dlp.exe", b"yt-dlp.exf"), SIG)


def test_changed_signature_is_refused():
    bad = bytearray(SIG)
    bad[-1] ^= 1
    with pytest.raises(pgpverify.SignatureError):
        pgpverify.verify_detached(SUMS, bytes(bad))


def test_garbage_is_refused():
    for junk in (b"", b"hello", b"\x89\x00", SUMS):
        with pytest.raises(pgpverify.SignatureError):
            pgpverify.verify_detached(SUMS, junk)


def test_other_key_is_refused():
    other = pgpverify.RsaKey("other", 0, pgpverify.YTDLP_KEY.n - 2, 65537)
    with pytest.raises(pgpverify.SignatureError, match="unknown key"):
        pgpverify.verify_detached(SUMS, SIG, other)


def test_ytdlp_package_requires_signature():
    for sysname, cpu in (("windows", "x64"), ("macos", "arm64"), ("linux", "x64")):
        pkg = next(p for p in tools.packages_for(sysname, cpu) if p.key == "yt-dlp")
        assert pkg.checksum_signature == ".sig"


def test_expected_checksum_checks_the_signature(monkeypatch):
    pkg = next(p for p in tools.packages_for("windows", "x64") if p.key == "yt-dlp")
    chain = [pkg.url, "https://github.com/yt-dlp/yt-dlp/releases/download/2026.12.12/yt-dlp.exe"]
    files = {
        "https://github.com/yt-dlp/yt-dlp/releases/download/2026.12.12/SHA2-256SUMS": SUMS,
        "https://github.com/yt-dlp/yt-dlp/releases/download/2026.12.12/SHA2-256SUMS.sig": SIG,
    }
    monkeypatch.setattr(tools, "_fetch_bytes", lambda url: files[url])
    assert len(tools.expected_checksum(pkg, chain)) == 64

    files[chain[1].rsplit("/", 1)[0] + "/SHA2-256SUMS"] = SUMS.replace(b"a", b"b", 1)
    with pytest.raises(RuntimeError, match="signature"):
        tools.expected_checksum(pkg, chain)
