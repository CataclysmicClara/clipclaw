"""yt-dlp plugin: News Corp Australia sites (NT News, news.com.au, ...).

These pages build their Brightcove player with JavaScript, so yt-dlp's
generic extractor sees no video. The server HTML does carry the Brightcove
account and video IDs, in an inline `videosArr` JSON list and in
`data-op-embedcode` / `vms-embedcode` attributes ("ACCOUNT-VIDEO"). This
extractor reads them and hands off to yt-dlp's Brightcove extractor.

ClipClaw loads it by passing --plugin-dirs to yt-dlp.
"""

import json
import re

from yt_dlp.extractor.brightcove import BrightcoveNewIE
from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import clean_html, smuggle_url

_SITES = (
    "ntnews", "news", "heraldsun", "dailytelegraph", "couriermail",
    "adelaidenow", "themercury", "geelongadvertiser", "cairnspost",
    "townsvillebulletin", "goldcoastbulletin", "theaustralian",
    "weeklytimesnow", "codesports", "kidsnews",
)


class ClipClawNewsCorpAUIE(InfoExtractor):
    IE_NAME = "newscorpau"
    IE_DESC = "News Corp Australia (NT News, news.com.au, Herald Sun, ...)"
    _VALID_URL = (
        r"https?://(?:www\.)?(?:%s)\.com\.au/(?:[^?#]+/)?(?P<id>[^/?#]+)/?(?:[?#]|$)"
        % "|".join(_SITES)
    )
    _EMBED_ATTR_RE = r'(?:data-op-embedcode|vms-embedcode|data-op-video-platform-id)\s*=\s*["\'](\d+)-(\d+)["\']'
    _PLATFORM_RE = r'"platform"\s*:\s*\{\s*"id"\s*:\s*"(\d+)-(\d+)"'

    def _videos_arr(self, webpage):
        start = webpage.find("videosArr")
        if start < 0:
            return []
        m = re.compile(r"videosArr\s*=\s*").search(webpage, start)
        if not m:
            return []
        try:
            data, _ = json.JSONDecoder().raw_decode(webpage[m.end():])
        except ValueError:
            return []
        return data if isinstance(data, list) else []

    def _real_extract(self, url):
        page_id = self._match_id(url)
        webpage = self._download_webpage(url, page_id)

        account = video = title = description = None
        entries = self._videos_arr(webpage)
        # On a video page the last path part is the CAPI ID of the video.
        chosen = next(
            (e for e in entries if isinstance(e, dict)
             and (e.get("CAPI") or {}).get("ID") == page_id),
            entries[0] if entries and isinstance(entries[0], dict) else None,
        )
        if chosen:
            m = re.fullmatch(r"(\d+)-(\d+)", str((chosen.get("platform") or {}).get("id") or ""))
            if m:
                account, video = m.groups()
                title = (chosen.get("headline") or {}).get("default")
                description = clean_html((chosen.get("standfirst") or {}).get("default"))

        if not video:
            m = re.search(self._EMBED_ATTR_RE, webpage) or re.search(self._PLATFORM_RE, webpage)
            if m:
                account, video = m.groups()

        if not video:
            # Not a page we understand: let the generic extractor try.
            return self.url_result(url, "Generic")

        bc_url = (
            f"https://players.brightcove.net/{account}/default_default/index.html?videoId={video}"
        )
        return self.url_result(
            smuggle_url(bc_url, {"referrer": url}),
            BrightcoveNewIE,
            video,
            title or self._og_search_title(webpage, default=None),
            description=description or self._og_search_description(webpage, default=None),
        )
