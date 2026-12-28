"""Pick the downloader for each link.

yt-dlp handles video from more than a thousand sites, and every option in
the window is built on it, so it gets every link unless another tool is
clearly better at that kind of link:

* gallery-dl: image and gallery sites, where yt-dlp has no extractor or
  only finds the videos (Pixiv, DeviantArt, Imgur albums, Reddit
  galleries, booru sites). It also gets a try at any link yt-dlp says it
  doesn't support, since it knows hundreds of sites yt-dlp doesn't.
  Pixiv goes to gallery-dl alone: yt-dlp can't read Pixiv at all, so
  handing it on would only add "Unsupported URL" to the error.
* Instaloader: Instagram profiles, image posts and stories. yt-dlp's
  Instagram profile extractor is marked broken, and it only saves the
  videos of a post.
* you-get: Youku, iQiyi, Mango TV, Tencent Video, Sohu and LeTV, whose
  yt-dlp extractors often break when the sites change their players.

Each link gets a chain of tools to try in order. When a tool fails, the
next one in the chain takes over. A Step's `when` says which failures
pass the link on: "any" for every failure, "unsupported" only for yt-dlp's
"Unsupported URL".
"""

from __future__ import annotations

import re
import urllib.parse
from dataclasses import dataclass
from typing import Iterable, List, Optional, Tuple

YTDLP = "yt-dlp"
GALLERY_DL = "gallery-dl"
YOU_GET = "you-get"
INSTALOADER = "Instaloader"

ANY = "any"
UNSUPPORTED = "unsupported"


@dataclass(frozen=True)
class Step:
    tool: str
    when: str = ANY  # which failure of the step before passes the link here


# Sites only gallery-dl can read: yt-dlp has no extractor for them, and
# its generic one only ever says "Unsupported URL".
GALLERY_ONLY = ("pixiv.net",)
# Sites where the other tool goes first and yt-dlp takes over if it fails.
GALLERY_FIRST = (
    "deviantart.com", "artstation.com", "danbooru.donmai.us", "gelbooru.com",
    "safebooru.org", "e621.net", "wallhaven.cc", "behance.net", "imgbox.com",
)
YOU_GET_FIRST = ("youku.com", "iqiyi.com", "mgtv.com", "v.qq.com", "tv.sohu.com", "le.com")

# Sites where yt-dlp goes first and the other tool takes over if it fails,
# for example an X post with only pictures ("No video could be found").
GALLERY_AFTER = (
    "twitter.com", "x.com", "reddit.com", "redd.it", "tumblr.com", "flickr.com", "imgur.com",
    "pinterest.com", "pinterest.co.uk", "pinterest.com.au", "pin.it", "bsky.app",
)
YOU_GET_AFTER = ("bilibili.com", "b23.tv", "acfun.cn", "douyin.com", "ixigua.com", "weibo.com", "kuaishou.com")

# Instagram's own pages, so instagram.com/<name>/ is read as a profile.
INSTAGRAM_PAGES = {
    "accounts", "explore", "direct", "about", "developer", "legal", "web", "reels", "p", "reel", "tv",
    "stories", "s", "challenge", "emails", "session", "privacy", "help",
}
IMAGE_EXT = re.compile(r"\.(?:jpe?g|png|gif|webp|avif|bmp)$", re.I)


def _host(url: str) -> str:
    try:
        host = urllib.parse.urlsplit(url.strip()).hostname or ""
    except ValueError:
        return ""
    return host.lower().rstrip(".")


def _on(host: str, sites: Iterable[str]) -> bool:
    return any(host == s or host.endswith("." + s) for s in sites)


def _parts(url: str) -> List[str]:
    try:
        path = urllib.parse.urlsplit(url.strip()).path
    except ValueError:
        return []
    return [p for p in path.split("/") if p]


@dataclass(frozen=True)
class InstagramTarget:
    """What Instaloader is asked for: its command line target and any
    options that go with it."""

    target: str
    options: Tuple[str, ...] = ()
    kind: str = "post"  # "post", "profile" or "stories"


def instagram_target(url: str) -> Optional[InstagramTarget]:
    """Read an Instagram link as an Instaloader target, or None if it
    isn't one Instaloader can take."""
    if not _on(_host(url), ("instagram.com",)):
        return None
    parts = _parts(url)
    if not parts:
        return None
    # instagram.com/<name>/p/<code>/ is the same post as /p/<code>/.
    for i, part in enumerate(parts[:-1]):
        if part in ("p", "reel", "reels", "tv") and re.fullmatch(r"[\w-]+", parts[i + 1]):
            return InstagramTarget(f"-{parts[i + 1]}")
    if parts[0] == "stories" and len(parts) >= 2 and re.fullmatch(r"[\w.]+", parts[1]):
        return InstagramTarget(parts[1], ("--stories-only",), "stories")
    if parts[0] not in INSTAGRAM_PAGES and re.fullmatch(r"[\w.]+", parts[0]):
        return InstagramTarget(parts[0], (), "profile")
    return None


# Bilibili's English pages put /en/ in front of the usual path
# (bilibili.com/en/video/BV...). yt-dlp and you-get only know the path
# without it, so such a link falls through to yt-dlp's generic extractor,
# which saves the web page instead of the video.
BILIBILI_LANG = re.compile(
    r"^/(?:en|[a-z]{2}-[a-z]{2,4})(?=/(?:video|bangumi|festival|list|medialist|audio|cheese)/)", re.I
)
# Query keys that only track where a click came from. Dropping them keeps
# the link short in the log and in file names, and never changes the video.
TRACKING_KEYS = {
    "trackid", "spm_id_from", "from_spm_id", "from_spmid", "vd_source", "share_source", "share_medium",
    "share_plat", "share_session_id", "share_tag", "share_from", "unique_k", "bbid", "buvid",
    "is_story_h5", "plat_id", "timestamp", "up_id", "seid",
}


def tidy_url(url: str) -> str:
    """The link with anything that stops the downloaders from reading it
    taken out. Only Bilibili links change for now: /en/ comes out of the
    path, and so do the tracking keys in the query. The video number, the
    part (?p=) and the start time (?t=) stay."""
    url = url.strip()
    host = _host(url)
    if not _on(host, ("bilibili.com",)):
        return url
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError:
        return url
    path = BILIBILI_LANG.sub("", parts.path)
    query = [
        (k, v) for k, v in urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
        if k.lower() not in TRACKING_KEYS and not k.lower().startswith("utm_")
    ]
    return urllib.parse.urlunsplit(
        (parts.scheme, parts.netloc, path, urllib.parse.urlencode(query), parts.fragment)
    )


def chain(url: str, enabled: bool = True, installed: Iterable[str] = (), live: bool = False) -> List[Step]:
    """The tools to try for url, in order. enabled is the "Use gallery-dl,
    you-get and Instaloader" tick box, and installed names the ones that
    are there. Live streams always go to yt-dlp."""
    if live or not enabled:
        return [Step(YTDLP)]
    host = _host(url)
    have = set(installed)
    steps = _chain(url, host)
    return [s for s in steps if s.tool == YTDLP or s.tool in have] or [Step(YTDLP)]


def _chain(url: str, host: str) -> List[Step]:
    parts = _parts(url)
    if _on(host, ("instagram.com",)):
        target = instagram_target(url)
        if target is None:
            return [Step(YTDLP)]
        is_video = bool(parts) and any(p in ("reel", "reels", "tv") for p in parts)
        if is_video:
            return [Step(YTDLP), Step(INSTALOADER)]
        return [Step(INSTALOADER), Step(YTDLP)]
    if _on(host, GALLERY_ONLY):
        return [Step(GALLERY_DL)]
    if _on(host, GALLERY_FIRST):
        return [Step(GALLERY_DL), Step(YTDLP)]
    if _on(host, ("imgur.com",)) and (
        (parts and parts[0] in ("a", "gallery")) or (host == "i.imgur.com" and IMAGE_EXT.search(url))
    ):
        return [Step(GALLERY_DL), Step(YTDLP)]
    if _on(host, ("reddit.com",)) and parts[:1] == ["gallery"]:
        return [Step(GALLERY_DL), Step(YTDLP)]
    if host == "i.redd.it" and IMAGE_EXT.search(url):
        return [Step(GALLERY_DL), Step(YTDLP)]
    if _on(host, YOU_GET_FIRST):
        return [Step(YOU_GET), Step(YTDLP)]
    if _on(host, GALLERY_AFTER):
        return [Step(YTDLP), Step(GALLERY_DL)]
    if _on(host, YOU_GET_AFTER):
        return [Step(YTDLP), Step(YOU_GET)]
    return [Step(YTDLP), Step(GALLERY_DL, UNSUPPORTED)]


def gallery_only(url: str) -> bool:
    """Whether url is on a site only gallery-dl can read (see GALLERY_ONLY)."""
    return _on(_host(url), GALLERY_ONLY)


def is_reddit(url: str) -> bool:
    return _on(_host(url), ("reddit.com", "redd.it"))


# ClipClaw's Reddit plugin for yt-dlp ends a picture post with this and the
# pictures' links (see ytdlp_plugins/.../clipclaw_reddit.py).
REDDIT_PICTURES = "This Reddit post has pictures and no video:"


def reddit_pictures(error: str) -> List[str]:
    """The picture links in yt-dlp's error for a Reddit post with only
    pictures. gallery-dl can fetch these without signing in to Reddit,
    which it can't do with the post's own link."""
    if REDDIT_PICTURES not in error:
        return []
    return re.findall(r"https://i\.redd\.it/\w+\.\w+", error.split(REDDIT_PICTURES, 1)[1])


def passes_on(step: Step, error: str) -> bool:
    """Whether the failure error of the step before step hands the link to step."""
    if step.when == ANY:
        return True
    return "Unsupported URL" in error


def label(steps: List[Step]) -> str:
    """What the links box shows next to a link: the tool that goes first,
    and the one that takes over if that one fails, as "yt-dlp/you-get".
    gallery-dl's try at a link yt-dlp doesn't support isn't shown, since
    for most links it never happens."""
    shown = [s.tool for s in steps if s.when == ANY]
    return "/".join(shown[:2])
