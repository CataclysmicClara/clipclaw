"""Reddit downloads without signing in, and plain words for cookie errors.

In 2026 Reddit stopped giving a post's details (its JSON) to visitors who
aren't signed in, so yt-dlp and gallery-dl both failed on every link. The
clipclaw_reddit plugin reads the post's public web page instead. The parser
runs here against stand-in pages, since CI can't count on reaching Reddit.
"""

import importlib.util
import os
import sys
from pathlib import Path

import pytest

from clipclaw import router, signin
from clipclaw.downloader import Job, Tools, build_other_args
from clipclaw.friendly import describe
from clipclaw.settings import Settings

ROOT = Path(__file__).parent.parent
PLUGIN = ROOT / "src/clipclaw/ytdlp_plugins/clipclaw/yt_dlp_plugins/extractor/clipclaw_reddit.py"
POST = "https://www.reddit.com/r/Stationeers/comments/1yn4fd9/my_first_time/"
SIGNED = "https://v.redd.it/abc123def4567/HLSPlaylist.m3u8?a=1800000000%2CZm9v&amp;v=1&amp;f=sd"
YTDLP_REFUSED = (
    "ERROR: [Reddit] 1yn4fd9: Account authentication is required. Use --cookies-from-browser or --cookies "
    "for the authentication."
)
GALLERY_REFUSED = '[reddit][error] "You\'ve been blocked by network security."'
CHROME_LOCKED = (
    "ERROR: Could not copy Chrome cookie database. See  https://github.com/yt-dlp/yt-dlp/issues/7271  for more info"
)
NO_FIREFOX = "ERROR: could not find firefox cookies database in 'C:\\\\Users\\\\x\\\\Mozilla\\\\Firefox\\\\Profiles'"


@pytest.fixture(scope="module")
def plugin():
    """The plugin module, loaded the way yt-dlp does. Loading it swaps
    yt-dlp's own Reddit extractor, so put that back afterwards."""
    pytest.importorskip("yt_dlp")
    from yt_dlp.extractor import reddit
    from yt_dlp.globals import plugin_ies_overrides

    original = reddit.RedditIE
    spec = importlib.util.spec_from_file_location("clipclaw_reddit", PLUGIN)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    yield mod
    reddit.RedditIE = original
    plugin_ies_overrides.value.pop(original, None)


def page(kind="video", href="https://v.redd.it/abc123def4567", body="", post_id="1yn4fd9"):
    return f"""<html><body>
<shreddit-post id="t3_zzzzzzz" post-type="video" content-href="https://v.redd.it/wrongone" post-title="Promoted">
</shreddit-post>
<shreddit-post class="block" id="t3_{post_id}" post-type="{kind}" content-href="{href}"
  post-title="My first time &gt; yours &quot;ok&quot;" author="someone" subreddit-prefixed-name="r/Stationeers"
  created-timestamp="2026-12-20T10:11:12.000000+0000" score="12" comment-count="3">{body}</shreddit-post>
<shreddit-comment><shreddit-player src="https://v.redd.it/incomment/HLSPlaylist.m3u8"></shreddit-player></shreddit-comment>
</body></html>"""


def test_page_gives_the_signed_video_link(plugin):
    body = f'<shreddit-player poster="x" src="{SIGNED}" packaged-media-json="{{&quot;a&quot;:1}}"></shreddit-player>'
    found = plugin.read_page(page(body=body), "1yn4fd9")
    assert found["video"] == "abc123def4567"
    assert found["src"] == SIGNED.replace("&amp;", "&")
    assert found["post"]["post-title"] == 'My first time > yours "ok"'


def test_page_without_a_player_uses_the_posts_own_link(plugin):
    """Not the video of the promoted post above it or the comment below."""
    found = plugin.read_page(page(), "1yn4fd9")
    assert (found["video"], found["src"]) == ("abc123def4567", None)


def test_page_with_pictures_gives_the_full_size_links(plugin):
    body = (
        '<img src="https://preview.redd.it/my-first-time-v0-aaa111.jpg?width=640&amp;s=1">'
        '<img src="https://preview.redd.it/my-first-time-v0-aaa111.jpg?width=1080&amp;s=2">'
        '<img src="https://preview.redd.it/bbb222.png?width=640">'
    )
    found = plugin.read_page(page("gallery", "https://www.reddit.com/gallery/1yn4fd9", body), "1yn4fd9")
    assert found["pictures"] == ["https://i.redd.it/aaa111.jpg", "https://i.redd.it/bbb222.png"]
    assert plugin.read_page(page("image", "https://i.redd.it/ccc333.jpeg"), "1yn4fd9")["pictures"] == [
        "https://i.redd.it/ccc333.jpeg"
    ]


def test_page_with_a_link_elsewhere_hands_it_on(plugin):
    assert plugin.read_page(page("link", "https://youtu.be/abc"), "1yn4fd9")["link"] == "https://youtu.be/abc"
    for own in ("https://www.reddit.com/r/x/", "https://i.redd.it/x.jpg"):
        assert plugin.read_page(page("link", own), "1yn4fd9")["link"] is None


def test_a_page_without_the_post_gives_nothing(plugin):
    """Reddit's "blocked by network security" page, for one."""
    assert plugin.read_page("<html>You've been blocked by network security.</html>", "1yn4fd9") is None
    assert plugin.read_page(page(post_id="other12"), "1yn4fd9") is None


EMBED = "https://embed.reddit.com/r/Stationeers/comments/1yn4fd9/?embed=true"
CHALLENGE = '<html><form method="GET"><input name="js_challenge" value="1"></form></html>'
PACKAGED = (
    "{&quot;playbackMp4s&quot;:{&quot;permutations&quot;:["
    "{&quot;source&quot;:{&quot;url&quot;:&quot;https://packaged-media.redd.it/abc123def4567/pb/m2-res_480p.mp4?m=D&amp;v=1&quot;,"
    "&quot;dimensions&quot;:{&quot;width&quot;:854,&quot;height&quot;:480}}},"
    "{&quot;source&quot;:{&quot;url&quot;:&quot;https://packaged-media.redd.it/abc123def4567/pb/m2-res_720p.mp4?m=D&amp;v=1&quot;,"
    "&quot;dimensions&quot;:{&quot;width&quot;:1280,&quot;height&quot;:720}}}]}}"
)


def test_embed_page_gives_the_ready_made_mp4s(plugin):
    found = plugin.read_embed(f'<shreddit-player poster="a>b" packaged-media-json="{PACKAGED}"></shreddit-player>')
    assert found["video"] == "abc123def4567"
    assert [(f["height"], f["url"][-8:]) for f in found["packaged"]] == [(480, "?m=D&v=1"), (720, "?m=D&v=1")]


def test_embed_page_gives_the_signed_playlist(plugin):
    found = plugin.read_embed(f'<a href="https://v.redd.it/abc123def4567">x</a><video src="{SIGNED}"></video>')
    assert (found["video"], found["src"]) == ("abc123def4567", SIGNED.replace("&amp;", "&"))


def test_embed_page_gives_pictures(plugin):
    found = plugin.read_embed('<img src="https://preview.redd.it/my-first-time-v0-aaa111.jpg?width=640&amp;s=1">')
    assert found["pictures"] == ["https://i.redd.it/aaa111.jpg"]
    assert found["video"] is None


@pytest.mark.parametrize("attribute", [None, "", "x", "[]", "{}", '{"playbackMp4s":{"permutations":[1,{"source":{}}]}}'])
def test_odd_packaged_media_is_ignored(plugin, attribute):
    assert plugin.packaged_formats(attribute) == []


def test_the_log_says_what_reddit_sent(plugin):
    assert plugin.read_embed(CHALLENGE) is None
    assert plugin.what_came(CHALLENGE) == "a robot check"
    assert "blocked" in plugin.what_came("You've been blocked by network security.")
    assert plugin.what_came("<title>Hello &amp; you</title>") == 'a page called "Hello & you" (30 characters)'
    assert plugin.what_came(False) == "nothing"


def test_the_embed_page_comes_first(plugin, monkeypatch):
    ie, asked = _reddit(plugin, monkeypatch, YTDLP_REFUSED, CHALLENGE, embed=f'<video src="{SIGNED}"></video>')
    info = ie._real_extract(POST)
    assert asked == [EMBED]
    # The page has no title, so it comes from the link.
    assert (info["id"], info["title"]) == ("abc123def4567", "My first time")


def _reddit(plugin, monkeypatch, error, webpage, embed=False):
    import yt_dlp
    from yt_dlp.utils import ExtractorError

    def refuse(self, url):
        raise ExtractorError(error, expected=True)

    monkeypatch.setattr(plugin.ClipClawRedditIE.__wrapped__, "_real_extract", refuse)
    monkeypatch.setattr(plugin, "video_formats",
                        lambda ie, vid, display, signed=None: ([{"url": signed or vid, "format_id": "x"}], {}))
    ie = plugin.ClipClawRedditIE(yt_dlp.YoutubeDL({"quiet": True}))
    asked = []
    monkeypatch.setattr(ie, "_download_webpage", lambda url, *a, **k: asked.append(url) or (embed if "embed." in url else webpage))
    return ie, asked


def test_refused_post_is_read_from_its_page(plugin, monkeypatch):
    ie, asked = _reddit(plugin, monkeypatch, YTDLP_REFUSED, page(), embed="<html></html>")
    info = ie._real_extract(POST)
    assert asked == [EMBED, "https://www.reddit.com/r/Stationeers/comments/1yn4fd9/"]
    assert (info["id"], info["display_id"]) == ("abc123def4567", "1yn4fd9")
    assert (info["uploader"], info["channel_id"], info["like_count"]) == ("someone", "Stationeers", 12)
    assert info["timestamp"] == 1797761472


@pytest.mark.parametrize("error, webpage, reads_page", [
    (YTDLP_REFUSED, "<html>blocked</html>", True),
    (YTDLP_REFUSED, False, True),
    # Private and quarantined posts stay closed: the page isn't even asked for.
    ("Private subreddit; an account that has been approved is required", page(), False),
    ("Quarantined subreddit; an account that has opted in is required", page(), False),
])
def test_yt_dlps_own_error_stays_when_the_page_doesnt_help(plugin, monkeypatch, error, webpage, reads_page):
    from yt_dlp.utils import ExtractorError

    ie, asked = _reddit(plugin, monkeypatch, error, webpage)
    with pytest.raises(ExtractorError) as exc:
        ie._real_extract(POST)
    assert error.split(".")[0] in str(exc.value)
    assert bool(asked) == reads_page


def test_picture_posts_name_their_pictures(plugin, monkeypatch):
    from yt_dlp.utils import ExtractorError

    ie, _ = _reddit(plugin, monkeypatch, YTDLP_REFUSED, page("image", "https://i.redd.it/ccc333.jpeg"))
    with pytest.raises(ExtractorError) as exc:
        ie._real_extract(POST)
    assert plugin.PICTURES == router.REDDIT_PICTURES
    assert router.reddit_pictures(str(exc.value)) == ["https://i.redd.it/ccc333.jpeg"]


@pytest.mark.parametrize("url", [
    "https://v.redd.it/abc123def4567",
    "https://v.redd.it/abc123def4567/DASHPlaylist.mpd",
    SIGNED.replace("&amp;", "&"),
])
def test_v_redd_it_links(plugin, url):
    assert plugin.ClipClawVRedditIE.suitable(url)
    assert plugin.ClipClawVRedditIE._match_id(url) == "abc123def4567"
    assert not plugin.ClipClawVRedditIE.suitable(POST)


def test_both_playlists_are_asked_for(plugin):
    """The unsigned HLS link is refused for some videos, the DASH one isn't."""
    asked = []

    class FakeIE:
        def _extract_m3u8_formats_and_subtitles(self, url, *a, fatal, **k):
            asked.append((url, fatal))
            return [], {}

        def _extract_mpd_formats_and_subtitles(self, url, *a, fatal, **k):
            asked.append((url, fatal))
            return [{"format_id": "dash"}], {}

        def _merge_subtitles(self, *a, **k):
            pass

    formats, _ = plugin.video_formats(FakeIE(), "abc", "abc")
    assert formats == [{"format_id": "dash"}]
    assert asked == [("https://v.redd.it/abc/HLSPlaylist.m3u8", False), ("https://v.redd.it/abc/DASHPlaylist.mpd", False)]


# ------------------------------------------------------------ pictures


def test_gallery_dl_gets_the_picture_links(tmp_path):
    pictures = ["https://i.redd.it/a1.jpg", "https://i.redd.it/b2.png"]
    args = build_other_args("gallery-dl", POST, tmp_path, Settings(), pictures)
    assert args[-3:] == ["--", *pictures]
    assert 'extractor.directlink.directory=["reddit", "Stationeers"]' in args
    assert "extractor.directlink.filename=1yn4fd9 {filename}.{extension}" in args
    # Without pictures nothing changes.
    assert build_other_args("gallery-dl", POST, tmp_path, Settings())[-2:] == ["--", POST]
    assert not any("directlink" in a for a in build_other_args("gallery-dl", POST, tmp_path, Settings()))


def _job(tmp_path, logs, browser=""):
    fake = Path(sys.executable)
    tools = Tools(fake, fake, fake, extras={"gallery-dl": tmp_path})
    return Job(tools, Settings(output_dir=str(tmp_path / "out"), cookies_browser=browser), log=logs.append,
               progress=lambda *a: None)


def _failing(message):
    def fail(*args, **kwargs):
        raise RuntimeError(message)
    return fail


def test_a_picture_post_goes_to_gallery_dl_by_its_pictures(tmp_path, monkeypatch):
    logs, asked = [], []
    job = _job(tmp_path, logs)
    monkeypatch.setattr(job, "_run_ytdlp", _failing(f"ERROR: [Reddit] 1: {router.REDDIT_PICTURES} https://i.redd.it/a1.jpg"))
    monkeypatch.setattr(job, "_run_other", lambda tool, url, out, pictures: asked.append((tool, url, pictures)) or [])
    job.run(POST)
    assert asked == [("gallery-dl", POST, ["https://i.redd.it/a1.jpg"])]
    assert "This post has pictures and no video, so gallery-dl gets the pictures." in logs


# -------------------------------------------------------- plain-word errors


@pytest.mark.parametrize("ytdlp, gallery, browser, expected", [
    (YTDLP_REFUSED, GALLERY_REFUSED, "", "Reddit only shows this post to people who are signed in"),
    (CHROME_LOCKED, GALLERY_REFUSED, "chrome", "ClipClaw couldn't read your Chrome cookies"),
    (CHROME_LOCKED, GALLERY_REFUSED, "edge", "ClipClaw couldn't read your Edge cookies"),
    (NO_FIREFOX, GALLERY_REFUSED, "firefox", "ClipClaw found no Firefox cookies on this computer"),
    (YTDLP_REFUSED, GALLERY_REFUSED, "firefox", "even with your Firefox cookies"),
])
def test_a_failed_reddit_link_says_what_to_do(tmp_path, monkeypatch, ytdlp, gallery, browser, expected):
    job = _job(tmp_path, [], browser)
    monkeypatch.setattr(job, "_run_ytdlp", _failing(ytdlp))
    monkeypatch.setattr(job, "_run_other", _failing(gallery))
    with pytest.raises(RuntimeError) as exc:
        job.run(POST)
    assert expected in str(exc.value)
    assert "Retry failed" in str(exc.value)
    assert "issues/7271" not in str(exc.value)


def test_reddit_is_tried_without_cookies_that_cant_be_read(tmp_path, monkeypatch):
    """The log used to say "untick Use cookies from" after that had already
    failed, and "use Firefox cookies" after that had failed too."""
    logs, browsers = [], []
    job = _job(tmp_path, logs, "firefox")

    def ytdlp(*args):
        browsers.append(job.settings.cookies_browser)
        if job.settings.cookies_browser:
            raise RuntimeError(NO_FIREFOX)
        return [tmp_path / "x.mp4"]

    monkeypatch.setattr(job, "_run_ytdlp", ytdlp)
    assert job.run(POST) == [tmp_path / "x.mp4"]
    assert browsers == ["firefox", ""]
    assert job.settings.cookies_browser == "firefox"
    # Other sites may need the cookies, so they aren't tried without.
    browsers.clear()
    with pytest.raises(RuntimeError, match="found no Firefox cookies"):
        job.run("https://www.youtube.com/watch?v=x")
    assert browsers == ["firefox"]
    assert "ntick" not in signin.explain(NO_FIREFOX, POST, "firefox")


def test_cookie_errors_are_explained_for_every_site():
    text = signin.explain(CHROME_LOCKED, "https://www.youtube.com/watch?v=x", "chrome")
    assert "sign in to the site in Firefox" in text
    assert "Reddit" not in text
    assert "Pick the browser" in signin.explain("could not find opera cookies database in x", "https://x.com/a", "opera")


def test_other_errors_stay_as_they_are(tmp_path, monkeypatch):
    assert signin.explain("ERROR: Video unavailable", POST, "firefox") is None
    assert signin.explain(YTDLP_REFUSED, "https://example.com/x") is None
    job = _job(tmp_path, [])
    monkeypatch.setattr(job, "_run_ytdlp", _failing("ERROR: one"))
    monkeypatch.setattr(job, "_run_other", _failing("two"))
    with pytest.raises(RuntimeError, match="yt-dlp: ERROR: one / gallery-dl: two"):
        job.run(POST)


def test_the_log_reads_well():
    assert describe("[Reddit+clipclaw] Extracting URL: https://x") == "Looking up the link on Reddit."
    assert "other websites" in describe("[Reddit+clipclaw] 1yn4fd9: Reading the post's embed page")
    said = "No video or pictures in the embed page. Reddit sent a robot check."
    assert describe(f"[Reddit+clipclaw] 1yn4fd9: {said}") == said


@pytest.mark.skipif(os.name == "nt", reason="runs yt-dlp from this Python")
def test_yt_dlp_loads_the_plugin():
    pytest.importorskip("yt_dlp")
    import subprocess

    from clipclaw.downloader import PLUGIN_DIR
    out = subprocess.run([sys.executable, "-m", "yt_dlp", "--ignore-config", "-v", "--plugin-dirs", str(PLUGIN_DIR)],
                         capture_output=True, text=True, timeout=60)
    assert "clipclaw (RedditIE)" in out.stderr and "ClipClawVRedditIE" in out.stderr, out.stderr
