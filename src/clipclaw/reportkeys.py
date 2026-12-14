"""Command-line tools for encrypted reports.

clipclaw-keys new       make a key pair (once)
clipclaw-keys show      print the public key for an existing private key
clipclaw-decrypt        read and decrypt the reports on the ntfy topic
clipclaw-decrypt --paste    decrypt one report copied to the clipboard
clipclaw-decrypt FILE       decrypt reports saved in a text file
clipclaw-decrypt --json PATH    decrypt an archive of the topic saved as JSON Lines
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
import unicodedata
import urllib.request
from pathlib import Path
from typing import Iterator, List, Optional, Tuple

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
            # utf-8-sig: Notepad's "UTF-8 with BOM" would otherwise put an
            # invisible character in front of the key.
            lines = p.read_text(encoding="utf-8-sig").splitlines()
        except (OSError, UnicodeDecodeError) as exc:
            sys.exit(f"Can't read key file {p}: {exc}")
        for number, line in enumerate(lines, 1):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            try:
                reportcrypto.public_from_private(line)
            except Exception:
                sys.exit(f"Line {number} of {p} isn't a valid private key.")
            keys.append(line)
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
        # Create the file readable by you only from the start (on macOS and
        # Linux; Windows ignores the mode, and your profile folder is
        # already private). O_EXCL refuses to replace a file that appeared
        # since the check above.
        try:
            fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            sys.exit(f"{out} already exists. Move it first if you really want a new key.")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(
                "# ClipClaw report private key. KEEP THIS SECRET AND BACKED UP.\n"
                "# Anyone with this file can read reports. If you lose it, reports\n"
                "# sent with its public key can never be read.\n"
                f"{private}\n"
            )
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


# Bidirectional controls can reorder how a line displays.
_BIDI = set("\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")


def safe_text(text: str) -> str:
    """Make untrusted report text harmless to print in a terminal.

    Anyone can post to the topic, and anyone can encrypt a report to the
    public key. Escape codes in a title or message could rewrite the
    screen, hide other reports, or set your clipboard (OSC 52). Keep
    newlines and tabs; show every other control character as "?".
    """
    out = []
    for ch in text.replace("\r\n", "\n"):
        if ch in "\n\t":
            out.append(ch)
        elif unicodedata.category(ch) == "Cc" or ch in _BIDI:
            out.append("?")
        else:
            out.append(ch)
    return "".join(out)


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


def _header(when: float, title: str) -> str:
    try:
        stamp = datetime.datetime.fromtimestamp(when or 0).strftime("%Y-%m-%d %H:%M")
    except (OverflowError, OSError, ValueError, TypeError):
        stamp = "unknown time"
    title = safe_text(title or "(no title)").replace("\n", " ")
    return f"===== {stamp}  {title} ====="


def _archive_files(path: Path) -> Tuple[Path, List[Path]]:
    """The archive folder and the JSON Lines files to read, oldest first.

    PATH can be one file, or a folder of monthly messages-YYYY-MM.jsonl
    files. Attachment paths in the archive are relative to the folder.
    """
    if path.is_dir():
        files = sorted(path.glob("messages-*.jsonl")) or sorted(path.glob("*.jsonl"))
        return path, files
    return path.parent, [path]


def _read_attachment(folder: Path, rel: str) -> str:
    target = (folder / rel).resolve()
    # The name comes from the archive, so don't follow it out of the folder.
    if folder.resolve() not in target.parents:
        raise ValueError(f"attachment path {rel!r} points outside the archive folder")
    with open(target, encoding="utf-8", errors="replace") as f:
        return f.read(1_000_000)


def archive_messages(path: Path) -> Iterator[Tuple[float, str, Optional[str], Optional[str]]]:
    """Yield (send time, title, message text, problem) for every message in
    a JSON Lines archive, oldest file first, each ntfy ID once.

    Each line holds {"ntfy": <message as ntfy sent it>} and, for reports
    over 4 KB that ntfy turned into a file, "attachment_file" (relative to
    the archive folder) or "attachment_error".
    """
    folder, files = _archive_files(path)
    if not files:
        raise FileNotFoundError(f"No .jsonl files in {path}")
    seen = set()
    for file in files:
        with open(file, encoding="utf-8-sig", errors="replace") as f:
            for number, line in enumerate(f, 1):
                if not line.strip():
                    continue
                try:
                    rec = json.loads(line)
                    msg = rec["ntfy"]
                    if not isinstance(msg, dict):
                        raise TypeError
                except (ValueError, KeyError, TypeError):
                    yield 0, f"{file.name} line {number}", None, "not a saved ntfy message, skipped"
                    continue
                if msg.get("event", "message") != "message":
                    continue
                msg_id = msg.get("id")
                if msg_id and msg_id in seen:
                    continue
                seen.add(msg_id)
                when = msg.get("time") if isinstance(msg.get("time"), (int, float)) else 0
                title = str(msg.get("title") or "(no title)")
                text: Optional[str] = str(msg.get("message") or "")
                problem = None
                if rec.get("attachment_file"):
                    try:
                        text = _read_attachment(folder, str(rec["attachment_file"]))
                    except (OSError, ValueError) as exc:
                        problem = f"couldn't read the attachment: {exc}"
                elif rec.get("attachment_error"):
                    problem = f"the logger couldn't save the attachment: {rec['attachment_error']}"
                yield when, title, text, problem


def _print_archive(path: Path, keys: List[str]) -> None:
    try:
        messages = list(archive_messages(path))
    except OSError as exc:
        sys.exit(f"Can't read {path}: {exc}")
    if not messages:
        print("No reports in the archive.")
        return
    for when, title, text, problem in messages:
        if text is None:
            print(f"[{safe_text(title)}: {problem}]\n")
            continue
        print(_header(when, title))
        if problem:
            print(f"[{safe_text(problem)}]")
        if text and (not problem or reportcrypto.find_armored(text)):
            print(safe_text(_show(text, keys)))
        print()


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


def _printable_stdout() -> None:
    """Never crash on a character the output can't show.

    On Windows, output sent to a file or a pipe (clipclaw-decrypt > out.txt)
    uses the ANSI code page, and an emoji or Chinese text in a report would
    stop the listing with UnicodeEncodeError. Show those as "?" instead.
    """
    try:
        sys.stdout.reconfigure(errors="replace")
    except (AttributeError, ValueError):
        pass


def decrypt_main(argv: List[str] = None) -> None:
    ap = argparse.ArgumentParser(
        prog="clipclaw-decrypt",
        description="Read encrypted ClipClaw reports. With no file, fetches the last 12 hours from the ntfy topic.",
    )
    ap.add_argument("file", nargs="?", help="a text file holding one or more copied reports")
    ap.add_argument("--paste", action="store_true", help="decrypt the report on the clipboard")
    ap.add_argument(
        "--json", metavar="PATH",
        help="decrypt a JSON Lines archive of the topic: one .jsonl file, or a folder of messages-YYYY-MM.jsonl files",
    )
    ap.add_argument("--key", action="append", default=[],
                    help=f"private key file; repeat for several (default {DEFAULT_KEY} or $CLIPCLAW_REPORT_KEY)")
    ap.add_argument("--topic", default=feedback.NTFY_URL, help="ntfy topic URL")
    args = ap.parse_args(argv)
    _printable_stdout()
    if sum(bool(x) for x in (args.file, args.paste, args.json)) > 1:
        ap.error("use only one of FILE, --paste and --json")
    keys = _read_keys(_key_paths(args.key))

    if args.json:
        _print_archive(Path(args.json).expanduser(), keys)
        return

    if args.paste or args.file:
        if args.paste:
            text = _clipboard()
        else:
            try:
                text = Path(args.file).read_text(encoding="utf-8-sig", errors="replace")
            except OSError as exc:
                sys.exit(f"Can't read {args.file}: {exc}")
        blocks = list(reportcrypto.ARMOR_RE.finditer(text))
        if not blocks:
            sys.exit("No encrypted report found.")
        for i, m in enumerate(blocks, 1):
            print(f"===== Report {i} =====")
            try:
                print(safe_text(reportcrypto.decrypt(m.group(0), keys)))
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
        print(_header(m.get("time") or 0, str(m.get("title") or "(no title)")))
        print(safe_text(_show(str(m.get("message") or ""), keys)))
        print()


if __name__ == "__main__":
    decrypt_main()
