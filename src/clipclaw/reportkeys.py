"""Command-line tools for encrypted reports.

clipclaw-keys new       make a key pair (once)
clipclaw-keys show      print the public key for an existing private key
clipclaw-decrypt        read and decrypt the reports on the ntfy topic
clipclaw-decrypt --paste    decrypt one report copied to the clipboard
clipclaw-decrypt FILE       decrypt reports saved in a text file
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
import urllib.request
from pathlib import Path
from typing import List

from . import feedback, reportcrypto

DEFAULT_KEY = Path.home() / "clipclaw-reports.key"


def _key_paths(args_keys: List[str]) -> List[Path]:
    if args_keys:
        return [Path(k).expanduser() for k in args_keys]
    env = os.environ.get("CLIPCLAW_REPORT_KEY")
    return [Path(env).expanduser()] if env else [DEFAULT_KEY]


def _read_keys(paths: List[Path]) -> List[str]:
    keys = []
    for p in paths:
        try:
            for line in p.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line and not line.startswith("#"):
                    keys.append(line)
        except OSError as exc:
            sys.exit(f"Can't read key file {p}: {exc}")
    if not keys:
        sys.exit("No private keys found.")
    return keys


# --------------------------------------------------------------------------
# clipclaw-keys
# --------------------------------------------------------------------------


def keys_main(argv: List[str] = None) -> None:
    ap = argparse.ArgumentParser(prog="clipclaw-keys", description="Manage the report encryption keys.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    new = sub.add_parser("new", help="make a new key pair")
    new.add_argument("--out", default=str(DEFAULT_KEY), help=f"private key file (default {DEFAULT_KEY})")
    show = sub.add_parser("show", help="print the public key for a private key file")
    show.add_argument("--key", default=str(DEFAULT_KEY))
    args = ap.parse_args(argv)

    if args.cmd == "new":
        out = Path(args.out).expanduser()
        if out.exists():
            sys.exit(f"{out} already exists. Move it first if you really want a new key.")
        private, public = reportcrypto.generate_keypair()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            "# ClipClaw report private key. KEEP THIS SECRET AND BACKED UP.\n"
            "# Anyone with this file can read reports. If you lose it, reports\n"
            "# sent with its public key can never be read.\n"
            f"{private}\n",
            encoding="utf-8",
        )
        try:
            out.chmod(0o600)
        except OSError:
            pass
        print(f"Private key saved to: {out}")
        print("Back it up (for example in your password manager) and never share it.\n")
        print(f"Public key (put this in ClipClaw):\n{public}\n")
        print(f"Key ID: {reportcrypto.key_id(public)}")
    else:
        for k in _read_keys([Path(args.key).expanduser()]):
            pub = reportcrypto.public_from_private(k)
            print(f"{pub}  (key ID {reportcrypto.key_id(pub)})")


# --------------------------------------------------------------------------
# clipclaw-decrypt
# --------------------------------------------------------------------------


def _show(text: str, keys: List[str]) -> str:
    """Return the readable form of one message body."""
    match = reportcrypto.find_armored(text)
    if not match:
        return text.strip() + "\n[this report was not encrypted]"
    before = text[: match.start()].strip()
    try:
        inner = reportcrypto.decrypt(match.group(0), keys)
    except ValueError as exc:
        inner = f"[can't decrypt: {exc}]"
    return (before + "\n" if before else "") + inner


def _fetch_topic(url: str) -> list:
    req = urllib.request.Request(
        url.rstrip("/") + "/json?poll=1&since=all", headers={"User-Agent": "ClipClaw-decrypt"}
    )
    from .tools import _opener

    with _opener().open(req, timeout=30) as resp:
        lines = resp.read().decode("utf-8").splitlines()
    return [m for m in (json.loads(l) for l in lines if l.strip()) if m.get("event") == "message"]


def _clipboard() -> str:
    try:
        import tkinter

        root = tkinter.Tk()
        root.withdraw()
        text = root.clipboard_get()
        root.destroy()
        return text
    except Exception as exc:
        sys.exit(f"Couldn't read the clipboard ({exc}). Save the report to a file and pass its name instead.")


def decrypt_main(argv: List[str] = None) -> None:
    ap = argparse.ArgumentParser(
        prog="clipclaw-decrypt",
        description="Read encrypted ClipClaw reports. With no file, fetches the last 12 hours from the ntfy topic.",
    )
    ap.add_argument("file", nargs="?", help="a text file holding one or more copied reports")
    ap.add_argument("--paste", action="store_true", help="decrypt the report on the clipboard")
    ap.add_argument("--key", action="append", default=[],
                    help=f"private key file; repeat for several (default {DEFAULT_KEY} or $CLIPCLAW_REPORT_KEY)")
    ap.add_argument("--topic", default=feedback.NTFY_URL, help="ntfy topic URL")
    args = ap.parse_args(argv)
    keys = _read_keys(_key_paths(args.key))

    if args.paste or args.file:
        text = _clipboard() if args.paste else Path(args.file).read_text(encoding="utf-8")
        blocks = list(reportcrypto.ARMOR_RE.finditer(text))
        if not blocks:
            sys.exit("No encrypted report found.")
        for i, m in enumerate(blocks, 1):
            print(f"===== Report {i} =====")
            try:
                print(reportcrypto.decrypt(m.group(0), keys))
            except ValueError as exc:
                print(f"[can't decrypt: {exc}]")
            print()
        return

    try:
        messages = _fetch_topic(args.topic)
    except Exception as exc:
        sys.exit(f"Couldn't fetch {args.topic}: {exc}")
    if not messages:
        print("No reports in the last 12 hours.")
        return
    for m in messages:
        when = datetime.datetime.fromtimestamp(m["time"]).strftime("%Y-%m-%d %H:%M")
        print(f"===== {when}  {m.get('title') or '(no title)'} =====")
        print(_show(m.get("message") or "", keys))
        print()


if __name__ == "__main__":
    decrypt_main()
