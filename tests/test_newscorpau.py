"""Tests for the bundled News Corp Australia yt-dlp plugin.

Needs the yt-dlp Python package (pip install yt-dlp). Skipped without it.
"""

import importlib.util
from pathlib import Path

import pytest

yt_dlp = pytest.importorskip("yt_dlp")

ROOT = Path(__file__).parent.parent
PLUGIN = ROOT / "src/clipclaw/ytdlp_plugins/clipclaw/yt_dlp_plugins/extractor/clipclaw_newscorpau.py"
FIXTURE = (Path(__file__).parent / "fixtures/ntnews_video_page.html").read_text(encoding="utf-8")
URL = ("https://www.ntnews.com.au/news/northern-territory/"
       "lightning-strikes-tree-in-virginia-northern-territory/video/52a893e868dad91b09fa0ba77fc35105")


def _ie_class():
    spec = importlib.util.spec_from_file_location("clipclaw_newscorpau", PLUGIN)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.ClipClawNewsCorpAUIE


def _extract(webpage, url=URL):
    cls = _ie_class()
    ie = cls(yt_dlp.YoutubeDL({"quiet": True}))
    ie._download_webpage = lambda *a, **k: webpage
    return ie._real_extract(url)


@pytest.mark.parametrize("url", [URL, URL + "#video", URL + "?nk=abc-123#video",
                                 "https://www.heraldsun.com.au/news/victoria/some-story/news-story/0123abcd"])
def test_url_matches(url):
    assert _ie_class().suitable(url)


def test_other_sites_do_not_match():
    assert not _ie_class().suitable("https://www.youtube.com/watch?v=abc")
    assert not _ie_class().suitable("https://www.abc.net.au/news/some-story/123")


def test_video_page_maps_to_brightcove():
    res = _extract(FIXTURE)
    assert res["_type"] == "url"
    assert res["ie_key"] == "BrightcoveNew"
    assert res["url"].startswith(
        "https://players.brightcove.net/5348771529001/default_default/index.html?videoId=6408056781112"
    )
    assert res["id"] == "6408056781112"
    assert res["title"] == "Lightning strikes tree in Virginia, Northern Territory"


def test_embed_attribute_fallback():
    page = '<div data-op-embedcode="111-222"></div>'
    res = _extract(page, "https://www.news.com.au/entertainment/story/news-story/abc123")
    assert "/111/default_default/" in res["url"] and "videoId=222" in res["url"]


def test_unknown_page_falls_back_to_generic():
    res = _extract("<html>no video here</html>")
    assert res["ie_key"] == "Generic"
