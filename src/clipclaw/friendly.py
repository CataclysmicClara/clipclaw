"""Plain-English versions of yt-dlp's log lines.

yt-dlp's messages are written for people who know how it works: "Downloading
tv samsung client config" means it's asking YouTube for settings while
pretending to be the YouTube app on a Samsung TV. describe() turns the common
ones into something anyone can follow. The log box shows these, and bug
reports always carry the original lines.
"""

from __future__ import annotations

import re
from pathlib import PureWindowsPath
from typing import Callable, List, Optional, Tuple

# yt-dlp asks YouTube for formats as different YouTube apps ("clients"),
# because each one gets a different set of formats.
CLIENTS = {
    "web": "website",
    "web safari": "website in Safari",
    "web embedded": "embedded player",
    "web creator": "YouTube Studio",
    "web music": "YouTube Music website",
    "mweb": "mobile website",
    "tv": "TV app",
    "tv simply": "basic TV app",
    "tv embedded": "embedded TV player",
    "tv samsung": "Samsung TV app",
    "android": "Android app",
    "android vr": "Android VR app",
    "android music": "YouTube Music Android app",
    "ios": "iPhone app",
    "visionos": "Apple Vision Pro app",
}

SITES = {
    "youtube": "YouTube",
    "youtube:tab": "YouTube",
    "generic": "the web page",
    "newscorpau": "News Corp",
    "vimeo": "Vimeo",
    "twitch:vod": "Twitch",
    "twitter": "X (Twitter)",
    "instagram": "Instagram",
    "tiktok": "TikTok",
    "facebook": "Facebook",
    "reddit": "Reddit",
    "v.redd.it": "Reddit",
    "dailymotion": "Dailymotion",
    "abc.net.au:iview": "ABC iview",
    "sbs": "SBS",
}

BROWSERS = {"firefox": "Firefox", "chrome": "Chrome", "edge": "Edge", "brave": "Brave", "opera": "Opera",
            "vivaldi": "Vivaldi", "chromium": "Chromium", "safari": "Safari", "whale": "Whale"}


def _site(tag: str) -> str:
    # A site ClipClaw's own yt-dlp plugin adds to is tagged "Reddit+clipclaw".
    tag = tag.lower().partition("+")[0]
    if tag in SITES:
        return SITES[tag]
    base = tag.split(":")[0]
    return SITES.get(base, tag.split(":")[0].capitalize())


def _client(name: str) -> str:
    name = name.strip().lower()
    return CLIENTS.get(name, f"{name} app")


def _name(path: str) -> str:
    # PureWindowsPath splits on both / and \, so this works for every system.
    return PureWindowsPath(path.strip().strip('"')).name


def _clock(text: str) -> str:
    if text == "inf":
        return "the end"
    try:
        seconds = float(text)
    except ValueError:
        return text
    whole = int(seconds)
    h, rest = divmod(whole, 3600)
    m, s = divmod(rest, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _formats(ids: str) -> str:
    if "+" in ids:
        return f"Picked the best video and audio streams (formats {ids})."
    return f"Picked format {ids}."


Rule = Tuple["re.Pattern[str]", Callable[["re.Match[str]"], str]]

# Order matters: the first match wins. "[x] ID: " is yt-dlp's usual
# "[extractor] video ID: message" layout.
_RULES: List[Rule] = [(re.compile(p), f) for p, f in [
    (r"\[(?P<site>[^\]]+)\] Extracting URL: ",
     lambda m: f"Looking up the link on {_site(m['site'])}."),
    (r"\[youtube\] [^:]+: Downloading (?P<c>.+?) client config$",
     lambda m: f"Getting YouTube's settings for its {_client(m['c'])}."),
    (r"\[youtube\] [^:]+: Downloading player (?P<v>\S+)$",
     lambda m: f"Downloading YouTube's player code (version {m['v']}). yt-dlp needs it to unlock the video."),
    (r"\[youtube\] [^:]+: Downloading (?P<c>.+?) player API JSON$",
     lambda m: f"Asking YouTube which formats it offers, posing as its {_client(m['c'])}."),
    (r"\[youtube\] [^:]+: Downloading initial data API JSON$",
     lambda m: "Reading the video's details."),
    (r"\[youtube\] (?:[^:]+: )?\[jsc:(?P<rt>\w+)\] Solving JS challenges",
     lambda m: f"Solving YouTube's download check with {m['rt']}. YouTube scrambles its video links until this is done."),
    (r"\[(?:Reddit|reddit)(?:\+clipclaw)?\] [^:]+: Reading the post's embed page$",
     lambda m: "Reddit wants a sign-in for the post's details, so reading the page it makes for other websites."),
    (r"\[(?:Reddit|reddit)(?:\+clipclaw)?\] [^:]+: Reading the post's public web page$",
     lambda m: "Trying the post's ordinary web page."),
    (r"\[(?:Reddit|reddit)(?:\+clipclaw)?\] [^:]+: (?P<t>No video or pictures in the .+)$",
     lambda m: m["t"]),
    (r"\[(?P<site>[^\]]+)\] [^:]+: Downloading (?:web)?page$",
     lambda m: f"Reading the video's page on {_site(m['site'])}."),
    (r"\[(?P<site>[^\]]+)\] [^:]+: Downloading (?:m3u8 information|MPD manifest|m3u8 manifest)",
     lambda m: "Getting the list of video qualities."),
    (r"\[youtube:tab\] [^:]+: Downloading (?:API JSON )?page #?(?P<n>\d+)",
     lambda m: f"Reading the playlist, page {m['n']}."),
    (r"\[download\] Downloading playlist: (?P<t>.+)$",
     lambda m: f"Reading the playlist \"{m['t']}\"."),
    (r"\[info\] [^:]+: Downloading \d+ format\(s\): (?P<ids>\S+)$",
     lambda m: _formats(m["ids"])),
    (r"\[info\] [^:]+: Downloading \d+ time ranges?: (?P<a>[\d.]+)-(?P<b>[\d.]+|inf)$",
     lambda m: f"Downloading only {_clock(m['a'])} to {_clock(m['b'])}."),
    (r"\[download\] Sleeping (?P<s>[\d.]+) seconds as required by the site",
     lambda m: f"Waiting {float(m['s']):g} seconds, because the site asks downloaders to slow down."),
    (r"\[download\] Destination: (?P<p>.+)$",
     lambda m: f"Saving to {_name(m['p'])}"),
    (r"\[download\] (?P<p>.+) has already been downloaded$",
     lambda m: f"Already downloaded: {_name(m['p'])}"),
    (r"\[Merger\] Merging formats into (?P<p>.+)$",
     lambda m: f"Joining the video and audio into {_name(m['p'])}"),
    (r"\[ExtractAudio\] Destination: (?P<p>.+)$",
     lambda m: f"Making the audio file {_name(m['p'])}"),
    (r"\[ExtractAudio\] Not converting audio (?P<p>.+?); ",
     lambda m: "The audio is already in that format, so it isn't converted."),
    (r"\[VideoRemuxer\] Remuxing video from (?P<a>\w+) to (?P<b>\w+)",
     lambda m: f"Repacking the video from {m['a'].upper()} to {m['b'].upper()}, without re-encoding."),
    (r"\[VideoRemuxer\] Not remuxing media file",
     lambda m: "The video is already in that format."),
    (r"\[info\] [^:]+: Downloading subtitles: (?P<l>.+)$",
     lambda m: f"Getting the subtitles ({m['l']})."),
    (r"\[info\] Writing video subtitles to: (?P<p>.+)$",
     lambda m: f"Saving the subtitles {_name(m['p'])}"),
    (r"\[info\] There are no subtitles for the requested languages",
     lambda m: "The site has no subtitles in that language."),
    (r"\[SubtitlesConvertor\] Converting subtitles",
     lambda m: "Turning the subtitles into SRT, so they can be burned in."),
    (r"\[SubtitlesConvertor\] There aren't any subtitles to convert",
     lambda m: "No subtitles to turn into SRT."),
    (r"\[MoveFiles\] Moving file (?P<a>.+?) to (?P<b>.+)$",
     lambda m: f"Moving {_name(m['a'])} into place."),
    (r"\[Metadata\] Adding metadata to ",
     lambda m: "Adding the title and other details to the file."),
    (r"\[Fixup\w*\] ",
     lambda m: "Fixing up the file so players read it correctly."),
    (r"Deleting original file (?P<p>.+?) \(pass -k to keep\)$",
     lambda m: f"Removing the temporary file {_name(m['p'])}"),
    # gallery-dl. Pixiv's app sign-in hides some works; gallery-dl finds
    # them through the website, which only shows the R-18 ones to a
    # signed-in browser.
    (r"\[pixiv\]\[warning\] No 'PHPSESSID' cookie set",
     lambda m: "Pixiv: to get works marked R-18 as well, sign in to Pixiv in your browser and tick "
               "Use cookies from. Without that, gallery-dl may skip some of them."),
    (r"(?:\[cookies\] )?Extracting cookies from (?P<b>\w+)",
     lambda m: f"Reading your {BROWSERS.get(m['b'].lower(), m['b'])} cookies."),
    (r"(?:\[cookies\] )?Extracted (?P<n>\d+) cookies from (?P<b>\w+)",
     lambda m: f"Read {m['n']} cookies from {BROWSERS.get(m['b'].lower(), m['b'])}."),
]]


def describe(line: str) -> Optional[str]:
    """The plain-English version of one yt-dlp log line, or None to show the
    line as it is. Warnings and errors are always shown as they are."""
    line = line.strip()
    if line.startswith(("WARNING:", "ERROR:")):
        return None
    for pattern, render in _RULES:
        m = pattern.match(line)
        if m:
            try:
                return render(m)
            except Exception:
                return None  # never lose a log line over a wording rule
    return None
