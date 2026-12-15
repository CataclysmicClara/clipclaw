"""Languages for the audio and subtitle pickers, and tidying subtitle files
before ffmpeg burns them into the picture."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

# Offered in the pickers before a link has been looked up. Codes are what
# sites put in yt-dlp's "language" field. A code also matches its regional
# versions, so "es" finds "es-419" and "es-ES" too.
LANGUAGES: Dict[str, str] = {
    "ar": "Arabic",
    "bn": "Bengali",
    "cs": "Czech",
    "da": "Danish",
    "de": "German",
    "el": "Greek",
    "en": "English",
    "es": "Spanish",
    "fi": "Finnish",
    "fil": "Filipino",
    "fr": "French",
    "he": "Hebrew",
    "hi": "Hindi",
    "hu": "Hungarian",
    "id": "Indonesian",
    "it": "Italian",
    "ja": "Japanese",
    "ko": "Korean",
    "ms": "Malay",
    "nl": "Dutch",
    "no": "Norwegian",
    "pl": "Polish",
    "pt": "Portuguese",
    "ro": "Romanian",
    "ru": "Russian",
    "sv": "Swedish",
    "ta": "Tamil",
    "th": "Thai",
    "tr": "Turkish",
    "uk": "Ukrainian",
    "vi": "Vietnamese",
    "zh": "Chinese",
}

_CODE_RE = re.compile(r"[A-Za-z]{2,3}(?:-[A-Za-z0-9]{1,8})*")


def valid_code(code: str) -> bool:
    """A language code like "en", "es-419" or "zh-Hans". Anything else is
    refused, because the code ends up inside a yt-dlp format filter."""
    return bool(_CODE_RE.fullmatch(code))


def language_name(code: str) -> str:
    """"Spanish (es)", "Spanish (es-419)", or just the code if unknown."""
    name = LANGUAGES.get(code.split("-")[0].lower())
    return f"{name} ({code})" if name else code


def audio_format(fmt: str, lang: str) -> str:
    """fmt with alternatives in lang put first, so yt-dlp takes the audio
    in that language when the video has it and fmt as it was when not.

    In "video+audio" the audio part gets the filter. A single file ("b",
    "ba") carries the audio itself, so it gets the filter.
    """
    if not lang or not valid_code(lang):
        return fmt
    want = f"[language^={lang}]"
    alts: List[str] = []
    for alt in fmt.split("/"):
        parts = alt.split("+")
        parts[-1] += want
        alt = "+".join(parts)
        if alt not in alts:
            alts.append(alt)
    return "/".join(alts + fmt.split("/"))


def sub_langs_arg(lang: str) -> str:
    """For --sub-langs: the language and its regional versions."""
    return f"{re.escape(lang)}(-.*)?"


# --------------------------------------------------------------------------
# SRT files
# --------------------------------------------------------------------------


@dataclass
class Cue:
    start: float
    end: float
    lines: List[str]


_TIME = r"(\d+):(\d{2}):(\d{2})[,.](\d{1,3})"
_TIMING_RE = re.compile(rf"\s*{_TIME}\s*-->\s*{_TIME}")


def _seconds(h: str, m: str, s: str, ms: str) -> float:
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms.ljust(3, "0")) / 1000


def parse_srt(text: str) -> List[Cue]:
    """Read an SRT file. Works line by line instead of splitting on blank
    lines, because YouTube's captions have blank lines inside cues."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").lstrip("﻿").split("\n")
    timings = [i for i, line in enumerate(lines) if _TIMING_RE.match(line)]
    cues = []
    for n, i in enumerate(timings):
        m = _TIMING_RE.match(lines[i])
        assert m
        stop = timings[n + 1] if n + 1 < len(timings) else len(lines)
        # The number on the line before the next timing is that cue's index.
        if n + 1 < len(timings) and stop - 1 > i and lines[stop - 1].strip().isdigit():
            stop -= 1
        body = [line.strip() for line in lines[i + 1:stop]]
        cues.append(Cue(_seconds(*m.groups()[:4]), _seconds(*m.groups()[4:]), [b for b in body if b]))
    return cues


def _stamp(seconds: float) -> str:
    ms = max(0, round(seconds * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def to_srt(cues: List[Cue]) -> str:
    return "".join(
        f"{n}\n{_stamp(c.start)} --> {_stamp(c.end)}\n" + "\n".join(c.lines) + "\n\n"
        for n, c in enumerate(cues, 1)
    )


def is_rolling(cues: List[Cue]) -> bool:
    """YouTube's auto-generated captions scroll: each cue repeats the line
    before it, with a 10 ms cue in between. Burned in as they are, every
    line shows twice."""
    if len(cues) < 4:
        return False
    tiny = sum(1 for c in cues if c.end - c.start < 0.05)
    return tiny / len(cues) >= 0.25


def unroll(cues: List[Cue]) -> List[Cue]:
    """One line at a time instead of scrolling: drop the 10 ms cues and the
    lines carried over from the cue before."""
    out = []
    previous: List[str] = []
    for c in cues:
        if c.end - c.start < 0.05:
            continue
        new = [line for line in c.lines if line not in previous]
        previous = c.lines
        if new:
            out.append(Cue(c.start, c.end, new))
    return out


def prepare(text: str, offset: float = 0.0) -> Tuple[str, int]:
    """Tidy an SRT file for burning in. offset is where a clip starts in the
    full video: subtitles are for the full video, the clip starts at 0.

    Returns the new SRT text and how many cues it has.
    """
    cues = [c for c in parse_srt(text) if c.lines]
    if is_rolling(cues):
        cues = unroll(cues)
    if offset:
        moved = []
        for c in cues:
            if c.end - offset <= 0:
                continue
            moved.append(Cue(max(0.0, c.start - offset), c.end - offset, c.lines))
        cues = moved
    return to_srt(cues), len(cues)


def pick_file(names: List[str], lang: str) -> Optional[int]:
    """Which of the downloaded subtitle files to use. yt-dlp names them
    "<video>.<language>.<ext>". The exact language beats a regional one."""
    if not names:
        return None
    langs = [n.rsplit(".", 2)[-2].lower() if n.count(".") >= 2 else "" for n in names]
    if lang.lower() in langs:
        return langs.index(lang.lower())
    return sorted(range(len(names)), key=lambda i: names[i])[0]
