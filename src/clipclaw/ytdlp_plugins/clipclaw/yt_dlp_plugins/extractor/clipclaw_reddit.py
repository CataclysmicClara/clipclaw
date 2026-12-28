"""yt-dlp plugin: Reddit posts without signing in, and v.redd.it links.

yt-dlp asks Reddit for a post's details as JSON (the post link plus
/.json). In 2026 Reddit stopped answering that for visitors who aren't
signed in, so yt-dlp ends with "Account authentication is required" even
for a public video (yt-dlp issue 17856). When the JSON is refused, this
plugin reads the post's embed page instead: the one Reddit makes for other
websites to show a post in. If that has nothing, it tries the post's
ordinary web page.

It only reads what Reddit shows every visitor. It doesn't answer CAPTCHAs
or Reddit's robot check, and private or quarantined posts still need an
account.

ClipClaw loads it by passing --plugin-dirs to yt-dlp.
"""

import html
import json
import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.extractor.reddit import RedditIE
from yt_dlp.utils import ExtractorError, clean_html, extract_attributes, int_or_none, unified_timestamp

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


def packaged_formats(attribute):
    """The formats in a player's packaged-media-json attribute: MP4s with
    sound that Reddit has ready for short videos."""
    try:
        media = json.loads(attribute or "")
        permutations = media["playbackMp4s"]["permutations"]
    except (ValueError, KeyError, TypeError):
        return []
    formats = []
    for item in permutations if isinstance(permutations, list) else []:
        source = item.get("source") if isinstance(item, dict) else None
        url = source.get("url") if isinstance(source, dict) else None
        if not isinstance(url, str) or not url.startswith("https://packaged-media.redd.it/"):
            continue
        size = source.get("dimensions") or {}
        height = int_or_none(size.get("height"))
        formats.append({
            "url": url,
            "format_id": f"packaged-{height or len(formats)}",
            "ext": "mp4",
            "width": int_or_none(size.get("width")),
            "height": height,
            "vcodec": "h264",
            "acodec": "aac",
        })
    return formats


def read_embed(webpage):
    """What the post's embed page shows, in the same form as read_page. The
    page holds one post and nothing else, so anything on v.redd.it or
    i.redd.it in it is the post's. None if there's no video or picture."""
    text = html.unescape(webpage)
    found = {"post": {}, "video": None, "src": None, "packaged": [], "pictures": [], "link": None}
    for m in re.finditer(r"<[\w-]+\s(?:[^>\"']|\"[^\"]*\"|'[^']*')*>", webpage):
        tag = m.group(0)
        if "packaged-media-json" in tag and not found["packaged"]:
            found["packaged"] = packaged_formats(extract_attributes(tag).get("packaged-media-json"))
        if "post-title" in tag and not found["post"]:
            found["post"] = extract_attributes(tag)
    signed = re.search(r"https://(?:cf\.)?v\.redd\.it/(?P<id>[\w-]+)/HLSPlaylist\.m3u8\?[^\s\"'<>\\]+", text)
    video = signed or re.search(_VIDEO_RE, text)
    if video:
        found["video"], found["src"] = video["id"], signed.group(0) if signed else None
    elif found["packaged"]:
        found["video"] = found["packaged"][0]["url"].split("/")[3]
    if not found["video"]:
        names = re.findall(_PICTURE_RE, text)
        found["pictures"] = [f"https://i.redd.it/{name}" for name in dict.fromkeys(names)]
    return found if found["video"] or found["pictures"] else None


def what_came(webpage):
    """What Reddit sent when there's no post in it, for the log."""
    if not webpage:
        return "nothing"
    if "js_challenge" in webpage:
        return "a robot check"
    if "blocked by network security" in webpage:
        return 'a "blocked by network security" page'
    title = re.search(r"<title[^>]*>(.*?)</title>", webpage, re.S)
    name = clean_html(title[1])[:80] if title else ""
    return f'a page called "{name}" ({len(webpage)} characters)' if name else f"a page of {len(webpage)} characters"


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
    found = {"post": post, "video": None, "src": None, "packaged": [], "pictures": [], "link": None}

    for tag in re.finditer(_TAG % r"shreddit-player(?:-\d+)?", body):
        player = extract_attributes(tag.group(0))
        src = player.get("src") or ""
        video = re.match(_VIDEO_RE, src)
        if video:
            found["video"] = video["id"]
            found["src"] = src if ".m3u8" in src else None
            found["packaged"] = packaged_formats(player.get("packaged-media-json"))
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
            for name, page_url, read in (
                ("embed", f"https://embed.reddit.com/{slug}/?embed=true", read_embed),
                ("public web", f"https://www.reddit.com/{slug}/", lambda page: read_page(page, post_id)),
            ):
                webpage = self._download_webpage(
                    page_url, post_id, f"Reading the post's {name} page",
                    f"Reddit refused the post's {name} page", fatal=False, impersonate="firefox")
                found = read(webpage or "")
                if found:
                    return self._from_page(found, post_id, url)
                self.to_screen(f"{post_id}: No video or pictures in the {name} page. Reddit sent {what_came(webpage)}.")
            raise

    def _from_page(self, found, post_id, url):
        post = found["post"]
        # Without a title in the page, the end of the link has it, as in
        # /comments/1yn4fd9/my_first_time/.
        words = re.search(r"/comments/\w+/(\w+)", url)
        title = post.get("post-title") or (
            words[1].replace("_", " ").capitalize() if words else f"Reddit post {post_id}")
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
                "formats": found["packaged"] + formats,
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
