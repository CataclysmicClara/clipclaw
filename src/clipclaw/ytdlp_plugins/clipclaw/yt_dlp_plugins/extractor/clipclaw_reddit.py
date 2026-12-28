"""yt-dlp plugin: Reddit posts without signing in, and v.redd.it links.

yt-dlp asks Reddit for a post's details as JSON (the post link plus
/.json). In 2026 Reddit stopped answering that for visitors who aren't
signed in, so yt-dlp ends with "Account authentication is required" even
for a public video (yt-dlp issue 17856). The post's ordinary web page is
still public, and it names the video. When the JSON is refused, this
plugin reads that page instead.

It only reads what Reddit shows every visitor. It doesn't answer CAPTCHAs,
and private or quarantined posts still need an account.

ClipClaw loads it by passing --plugin-dirs to yt-dlp.
"""

import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.extractor.reddit import RedditIE
from yt_dlp.utils import ExtractorError, extract_attributes, int_or_none, unified_timestamp

# What RedditIE says when Reddit refuses the JSON.
_REFUSED = ("Account authentication is required", "unable to access the Reddit API")
# downloader.py looks for this and hands the links after it to gallery-dl.
PICTURES = "This Reddit post has pictures and no video:"

_VIDEO_RE = r"https?://(?:cf\.)?v\.redd\.it/(?P<id>[\w-]+)"
_TAG = r"<%s(?=[\s>])(?:[^>\"']|\"[^\"]*\"|'[^']*')*>"
_PICTURE_RE = r"https://(?:i|preview)\.redd\.it/(?:[\w%-]*-v0-)?(\w+\.(?:jpe?g|png|gif|webp))"


def video_formats(ie, video_id, display_id, signed=None):
    """The formats and subtitles of a video on v.redd.it. Reddit signs the
    HLS link in its pages, and the signature unlocks 1080p. Without one,
    the HLS link is refused for some videos while the DASH one works, so
    this asks for both."""
    hls = signed or f"https://v.redd.it/{video_id}/HLSPlaylist.m3u8"
    formats, subtitles = ie._extract_m3u8_formats_and_subtitles(
        hls, display_id, "mp4", m3u8_id="hls", fatal=False)
    dash, dash_subs = ie._extract_mpd_formats_and_subtitles(
        f"https://v.redd.it/{video_id}/DASHPlaylist.mpd", display_id, mpd_id="dash", fatal=False)
    ie._merge_subtitles(dash_subs, target=subtitles)
    return formats + dash, subtitles


def read_page(webpage, post_id):
    """What the post's web page says about it: a dict with the post's
    attributes ("post"), its video ("video", with "src" if there's a signed
    link), its pictures ("pictures") and the link it points to ("link").
    None if the page doesn't hold the post."""
    for m in re.finditer(_TAG % "shreddit-post", webpage):
        post = extract_attributes(m.group(0))
        if post.get("id") == f"t3_{post_id}":
            break
    else:
        return None
    # Only the post itself: the comments and suggested posts below it have
    # videos and pictures of their own.
    end = webpage.find("</shreddit-post>", m.end())
    body = webpage[m.end():end if end >= 0 else len(webpage)]
    link = post.get("content-href") or ""
    found = {"post": post, "video": None, "src": None, "pictures": [], "link": None}

    for tag in re.finditer(_TAG % r"shreddit-player(?:-\d+)?", body):
        src = extract_attributes(tag.group(0)).get("src") or ""
        video = re.match(_VIDEO_RE, src)
        if video:
            found["video"] = video["id"]
            found["src"] = src if ".m3u8" in src else None
            return found
    video = re.match(_VIDEO_RE, link)
    if video:
        found["video"] = video["id"]
        return found

    kind = post.get("post-type")
    if kind in ("image", "gallery"):
        names = re.findall(_PICTURE_RE, f"{link} {body}")
        found["pictures"] = [f"https://i.redd.it/{name}" for name in dict.fromkeys(names)]
    elif re.match(r"https?://(?!(?:[\w-]+\.)*(?:reddit\.com|redd\.it)(?:[/:?#]|$))", link):
        found["link"] = link
    return found


class ClipClawRedditIE(RedditIE, plugin_name="clipclaw"):
    def _real_extract(self, url):
        try:
            return super()._real_extract(url)
        except ExtractorError as exc:
            if not any(text in str(exc) for text in _REFUSED):
                raise
            slug, post_id = self._match_valid_url(url).group("slug", "id")
            webpage = self._download_webpage(
                f"https://www.reddit.com/{slug}/", post_id, "Reading the post's public web page",
                "Reddit refused the public web page too", fatal=False, impersonate="firefox")
            found = read_page(webpage or "", post_id)
            if not found:
                raise
            return self._from_page(found, post_id)

    def _from_page(self, found, post_id):
        post = found["post"]
        title = post.get("post-title") or f"Reddit post {post_id}"
        info = {
            "title": title if len(title) <= 72 else title[:69] + "...",
            "alt_title": title,
            "uploader": post.get("author"),
            "channel_id": (post.get("subreddit-prefixed-name") or "").removeprefix("r/") or None,
            "timestamp": unified_timestamp(post.get("created-timestamp")),
            "like_count": int_or_none(post.get("score")),
            "comment_count": int_or_none(post.get("comment-count")),
        }
        if found["video"]:
            formats, subtitles = video_formats(self, found["video"], post_id, found["src"])
            return {
                **info,
                "id": found["video"],
                "display_id": post_id,
                "formats": formats,
                "subtitles": subtitles,
            }
        if found["link"]:
            return {**info, "_type": "url_transparent", "url": found["link"], "display_id": post_id}
        if found["pictures"]:
            raise ExtractorError(f"{PICTURES} {' '.join(found['pictures'])}", expected=True)
        raise ExtractorError("This Reddit post has no video in it", expected=True)


class ClipClawVRedditIE(InfoExtractor):
    IE_NAME = "v.redd.it"
    IE_DESC = "Direct links to Reddit videos (v.redd.it)"
    _VALID_URL = _VIDEO_RE

    def _real_extract(self, url):
        video_id = self._match_id(url)
        signed = url if "/HLSPlaylist.m3u8?" in url else None
        formats, subtitles = video_formats(self, video_id, video_id, signed)
        return {
            "id": video_id,
            "title": "Reddit video",
            "formats": formats,
            "subtitles": subtitles,
        }
