"""Send bug reports and feature requests to the developer's ntfy topic."""

from __future__ import annotations

import getpass
import os
import platform
import urllib.request

from . import __version__

NTFY_URL = os.environ.get(
    "CLIPCLAW_FEEDBACK_URL", "https://ntfy.sh/cataclysmicclara-clipclaw-reports"
)
# ntfy turns messages over 4096 bytes into attachments; stay under that.
MAX_BYTES = 3800

KINDS = {
    "bug": ("ClipClaw bug report", "bug"),
    "feature": ("ClipClaw feature request", "bulb"),
}


def username() -> str:
    """The OS login name (on Windows, the Windows username)."""
    try:
        name = getpass.getuser()
    except Exception:
        name = os.environ.get("USERNAME") or os.environ.get("USER") or ""
    return name.strip() or "unknown"


def system_info() -> str:
    return (
        f"User: {username()} | ClipClaw {__version__} | {platform.system()} {platform.release()} "
        f"({platform.machine()}) | Python {platform.python_version()}"
    )


def build_body(text: str, name: str = "") -> bytes:
    footer = "\n\n---\n"
    if name.strip():
        footer += f"Name: {name.strip()[:100]}\n"
    footer += system_info()
    body = text.strip().encode("utf-8")
    room = MAX_BYTES - len(footer.encode("utf-8"))
    if len(body) > room:
        body = body[: room - 20].decode("utf-8", "ignore").encode("utf-8") + " [cut off]".encode()
    return body + footer.encode("utf-8")


def send(kind: str, text: str, name: str = "") -> None:
    """POST the report. Raises on any failure so the caller can say so."""
    if not text.strip():
        raise ValueError("The message is empty.")
    title, tag = KINDS.get(kind, KINDS["bug"])
    req = urllib.request.Request(
        NTFY_URL,
        data=build_body(text, name),
        method="POST",
        headers={
            "Title": title,
            "Tags": tag,
            "Content-Type": "text/plain; charset=utf-8",
            "User-Agent": f"ClipClaw/{__version__}",
        },
    )
    from .tools import _opener  # certifi-aware HTTPS

    with _opener().open(req, timeout=15) as resp:
        if resp.status >= 300:
            raise RuntimeError(f"Server answered {resp.status}")


__all__ = ["send", "system_info", "build_body", "username", "KINDS"]
