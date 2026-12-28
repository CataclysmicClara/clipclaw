"""Plain words for downloads that fail over a sign-in or browser cookies.

yt-dlp and gallery-dl say what went wrong in their own terms ("Could not
copy Chrome cookie database"), and Job.run would join one such line from
each tool into a long error. explain() turns the common ones into what to
do next. The tools' own lines stay in the log above it.
"""

from __future__ import annotations

import re
from typing import Optional

from . import router
from .friendly import BROWSERS

RETRY = "Then press Retry failed."
AGAIN = "Then try again."  # where there's no failed download to retry
# The browser's cookie file is there, but Windows won't let anyone else read
# it (it's locked while the browser runs), or its contents are encrypted for
# the browser alone.
_LOCKED = re.compile(
    r"Could not copy Chrome cookie database|Failed to decrypt with DPAPI|cookies: \[Errno 13\] Permission denied", re.I
)
_MISSING = re.compile(r"could not find \w+ cookies database|Unable to find \w+ cookies database", re.I)
# Reddit turning away a visitor who isn't signed in: yt-dlp, then gallery-dl.
_REDDIT = ("Account authentication is required", "unable to access the Reddit API", "blocked by network security")


def cookies_unreadable(error: str) -> bool:
    """Whether error says the browser's cookies couldn't be read at all, so
    the site was never asked."""
    return bool(_MISSING.search(error) or _LOCKED.search(error))


def _firefox_steps(site: str, retry: str) -> str:
    return f"sign in to {site} in Firefox, open Advanced options, tick Use cookies from and pick Firefox. {retry}"


def explain(error: str, url: str, browser: str = "", retry: str = RETRY) -> Optional[str]:
    """What to do about error, or None if it isn't about signing in.
    browser is the one picked under Use cookies from, "" when it's off."""
    reddit = router.is_reddit(url)
    site = "Reddit" if reddit else "the site"
    name = BROWSERS.get(browser, browser.capitalize())
    if browser and _MISSING.search(error):
        text = f"ClipClaw found no {name} cookies on this computer, so {name} may not be installed or was never opened. "
        if browser == "firefox":
            text += f"Install Firefox and open it, then {_firefox_steps(site, retry)}"
        else:
            text += f"Pick the browser you're signed in to {site} with. {retry}"
    elif browser and _LOCKED.search(error):
        text = (
            f"ClipClaw couldn't read your {name} cookies. On Windows, {name} locks and encrypts them so other "
            f"programs can't. Firefox doesn't: {_firefox_steps(site, retry)}"
        )
    elif reddit and any(text in error for text in _REDDIT):
        if browser:
            return (
                f"Reddit turned this link away even with your {name} cookies. Check that you're signed in to "
                f"Reddit in {name} and that the post opens there. {retry}"
            )
        return (
            "Reddit only shows this post to people who are signed in, or it's turning away your connection. "
            f"Try this: {_firefox_steps(site, retry)}"
        )
    else:
        return None
    return text
