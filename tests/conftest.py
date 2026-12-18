"""Shared test setup.

Every test that builds the ClipClaw window starts the same update checks
the real app runs at start: ClipClaw asks PyPI for a newer version, then
the tools check downloads yt-dlp, ffmpeg, ffprobe and deno. In a test that
means real network traffic, and whenever PyPI has a newer ClipClaw than
the code under test, a real "ClipClaw x is available" window opens with a
grab on it. On the macOS Intel runner that window hung the test run until
GitHub cancelled it after 6 hours.

So by default PyPI says "you're up to date" and the tool check finds
nothing to do. A test that needs something else patches over this with
its own monkeypatch.setattr, which wins because it runs later.
"""

import pytest


@pytest.fixture(autouse=True)
def no_update_checks_online(monkeypatch):
    from clipclaw import __version__, selfupdate, tools

    monkeypatch.setattr(selfupdate, "fetch_latest", lambda: (__version__, ""))
    monkeypatch.setattr(tools, "update_all", lambda log=print, progress=None, **kwargs: tools.UpdateResult())
