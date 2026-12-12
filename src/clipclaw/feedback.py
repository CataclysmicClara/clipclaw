"""Send bug reports and feature requests to the developer's ntfy topic."""

from __future__ import annotations

import getpass
import os
import platform
import json
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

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


def scrub_log(log: str) -> str:
    """Hide the home folder (it usually holds the login name) in paths."""
    home = str(Path.home())
    if home and len(home) > 3:
        log = log.replace(home, "~")
    return log.strip()


def build_body(text: str, name: str = "", log: str = "") -> bytes:
    """Message, then as much of the log as fits (newest lines kept), then
    the sender line. ntfy turns anything over 4096 bytes into a file
    attachment, so the whole thing stays under MAX_BYTES."""
    footer = "\n\n---\n"
    if name.strip():
        footer += f"Name: {name.strip()[:100]}\n"
    footer += system_info()
    footer_b = footer.encode("utf-8")
    body = text.strip().encode("utf-8")
    room = MAX_BYTES - len(footer_b)
    if len(body) > room:
        body = body[: room - 20].decode("utf-8", "ignore").encode("utf-8") + " [cut off]".encode()
    log = scrub_log(log) if log else ""
    if log:
        header = "\n\n--- Log ---\n".encode("utf-8")
        log_room = room - len(body) - len(header)
        lines = log.splitlines()
        kept: list = []
        size = 0
        for line in reversed(lines):
            n = len(line.encode("utf-8")) + 1
            if size + n > log_room - 40:
                break
            kept.append(line)
            size += n
        if kept:
            kept.reverse()
            if len(kept) < len(lines):
                kept.insert(0, f"[{len(lines) - len(kept)} earlier lines left out]")
            body += header + "\n".join(kept).encode("utf-8")
    return body + footer_b


def send(*, kind: str, text: str, name: str = "", log: str = "") -> None:
    """Publish the report. Raises on any failure so the caller can say so.

    Uses ntfy's JSON publishing: topic, title, tags and message all travel
    in the request body. If anything between here and ntfy drops the body
    (some corporate proxies do, and urllib turns a redirected POST into a
    body-less GET), ntfy gets no topic and rejects the request, instead of
    posting an empty "triggered" message under our title. Redirects are
    refused for the same reason.
    """
    # Keyword-only arguments and a strict kind check stop automated package
    # scanners from posting to the topic. One installed ClipClaw from PyPI
    # and called this function with test values like "1" and "/tmp/pp-fuzz".
    if kind not in KINDS:
        raise ValueError(f"Unknown report kind: {kind!r}")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("The message is empty.")
    title, tag = KINDS[kind]
    parts = urllib.parse.urlsplit(NTFY_URL)
    server = f"{parts.scheme}://{parts.netloc}/"
    topic = parts.path.strip("/")
    message = build_body(text, name, log).decode("utf-8")
    payload = json.dumps(
        {"topic": topic, "title": title, "tags": [tag], "message": message}
    ).encode("utf-8")
    req = urllib.request.Request(
        server,
        data=payload,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "User-Agent": f"ClipClaw/{__version__}",
        },
    )
    from .tools import _opener  # certifi-aware HTTPS

    try:
        with _opener(follow_redirects=False).open(req, timeout=15) as resp:
            answer = resp.read(65536)
    except urllib.error.HTTPError as err:
        if 300 <= err.code < 400:
            raise RuntimeError(
                f"The connection was redirected (HTTP {err.code}), "
                "probably by a network proxy. Nothing was sent."
            ) from err
        raise RuntimeError(f"The server answered HTTP {err.code}.") from err
    try:
        result = json.loads(answer)
    except ValueError:
        raise RuntimeError("The server's answer wasn't from ntfy. A network proxy may be in the way.")
    if not result.get("id") or not (result.get("message") or "").strip():
        raise RuntimeError("ntfy didn't accept the message.")


__all__ = ["send", "system_info", "build_body", "username", "KINDS"]
