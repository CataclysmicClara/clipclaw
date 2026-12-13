"""Encrypt bug reports so only the holder of the private key can read them.

Format of an encrypted report (all ASCII, fits in an ntfy message):

    -----BEGIN CLIPCLAW REPORT v1 ab12cd34-----
    <base64, 76 characters per line>
    -----END CLIPCLAW REPORT-----

"ab12cd34" is the key ID: the first 8 hex digits of SHA-256 of the public
key, so the decrypt tool can tell which private key a report needs.

The base64 is a libsodium sealed box (X25519 + XSalsa20-Poly1305, via
PyNaCl) around zlib-compressed UTF-8 text. A sealed box uses a fresh
one-time key per message, so two reports can't be linked by their
ciphertext, and only the private key can open it.
"""

from __future__ import annotations

import base64
import hashlib
import re
import textwrap
import zlib
from typing import Iterable, List, Optional

BEGIN = "-----BEGIN CLIPCLAW REPORT v1 {kid}-----"
END = "-----END CLIPCLAW REPORT-----"
ARMOR_RE = re.compile(
    r"-----BEGIN CLIPCLAW REPORT v1 (?P<kid>[0-9a-f]{8})-----\s*(?P<b64>[A-Za-z0-9+/=\s]+?)\s*-----END CLIPCLAW REPORT-----"
)


def _nacl():
    import nacl.public  # imported lazily so ClipClaw starts fast

    return nacl.public


def key_id(public_key_b64: str) -> str:
    raw = base64.b64decode(public_key_b64)
    return hashlib.sha256(raw).hexdigest()[:8]


def generate_keypair() -> tuple:
    """Return (private_key_b64, public_key_b64)."""
    pub = _nacl()
    sk = pub.PrivateKey.generate()
    return (
        base64.b64encode(bytes(sk)).decode("ascii"),
        base64.b64encode(bytes(sk.public_key)).decode("ascii"),
    )


def public_from_private(private_key_b64: str) -> str:
    sk = _nacl().PrivateKey(base64.b64decode(private_key_b64.strip()))
    return base64.b64encode(bytes(sk.public_key)).decode("ascii")


def encrypt(plaintext: str, public_key_b64: str) -> str:
    pub = _nacl()
    box = pub.SealedBox(pub.PublicKey(base64.b64decode(public_key_b64)))
    sealed = box.encrypt(zlib.compress(plaintext.encode("utf-8"), 9))
    b64 = base64.b64encode(sealed).decode("ascii")
    return "\n".join([BEGIN.format(kid=key_id(public_key_b64)), *textwrap.wrap(b64, 76), END])


def find_armored(text: str) -> Optional[re.Match]:
    return ARMOR_RE.search(text or "")


def decrypt(armored: str, private_keys_b64: Iterable[str]) -> str:
    """Decrypt an armored report with whichever key matches.

    Raises ValueError if there's no armored block, no matching key, or the
    data is damaged.
    """
    match = find_armored(armored)
    if not match:
        raise ValueError("No encrypted report found in the text.")
    kid = match.group("kid")
    sealed = base64.b64decode(re.sub(r"\s+", "", match.group("b64")))
    pub = _nacl()
    tried: List[str] = []
    for sk_b64 in private_keys_b64:
        sk_b64 = sk_b64.strip()
        if key_id(public_from_private(sk_b64)) != kid:
            tried.append(key_id(public_from_private(sk_b64)))
            continue
        try:
            data = pub.SealedBox(pub.PrivateKey(base64.b64decode(sk_b64))).decrypt(sealed)
        except Exception as exc:
            raise ValueError(f"The report is damaged or was changed: {exc}") from exc
        return zlib.decompress(data).decode("utf-8")
    raise ValueError(
        f"This report was locked with key {kid}, and none of your keys match"
        + (f" (you have {', '.join(tried)})." if tried else ".")
    )
