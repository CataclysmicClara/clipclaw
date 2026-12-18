"""Sign in to Pixiv once, so gallery-dl can download from it.

gallery-dl reads Pixiv through the API of Pixiv's phone app, which needs a
"refresh token": a long-lived key that stands for your account. gallery-dl
gets one with `gallery-dl oauth:pixiv` in a terminal. ClipClaw does the
same steps from a window:

1. It opens Pixiv's sign-in page for the phone app in your browser, with a
   one-off secret (a PKCE code challenge) in the link.
2. You sign in. Pixiv then sends the browser to
   pixiv://account/login?code=..., a link meant for the phone app.
3. ClipClaw swaps that code (and the secret from step 1) for the refresh
   token, at the same address the phone app uses. The code only works for
   about 30 seconds.

On Windows ClipClaw adds itself as the program for pixiv:// links while
the sign-in window is open, so the browser hands the code straight to it
(see register_handler). Elsewhere, or if that doesn't work, you copy the
code from the browser's developer tools and ClipClaw picks it up from the
clipboard.

The token is saved in pixiv-login.json in the settings folder, written as a
gallery-dl config file, and handed to gallery-dl with -c for Pixiv links
only. It never goes on a command line or into the log.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import secrets
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Optional, Tuple

from . import paths

# The phone app's sign-in page and token address, and its public client
# id and secret, the same ones gallery-dl and pixivpy use.
LOGIN_URL = "https://app-api.pixiv.net/web/v1/login"
TOKEN_URL = "https://oauth.secure.pixiv.net/auth/token"
REDIRECT_URI = "https://app-api.pixiv.net/web/v1/users/auth/pixiv/callback"
CLIENT_ID = "MOBrBDS8blbauoSck0ZfDbtuzpyT"
CLIENT_SECRET = "lsACyCD94FhDUtGTXi3QzcFE2uU1hqtDaKeqrdwj"
USER_AGENT = "PixivAndroidApp/5.0.234 (Android 11; Pixel 5)"

HOSTS = ("pixiv.net",)
# A sign-in code is about 43 letters, digits, - and _.
CODE_RE = re.compile(r"[\w-]{20,}")
CALLBACK_ARG = "--pixiv-callback"

# What gallery-dl says when it has no token, or the token stopped working.
NO_TOKEN = "'refresh-token' required"
BAD_TOKEN = "Invalid refresh token"
SIGN_IN_HELP = (
    "Pixiv needs you to sign in once before ClipClaw can download from it. Open Advanced options, "
    "press Sign in to Pixiv, and follow the steps. Then press Retry failed."
)
EXPIRED_HELP = (
    "Pixiv didn't accept the saved sign-in, or ClipClaw couldn't reach Pixiv to check it. If other "
    "sites download fine, open Advanced options, press Sign in to Pixiv and sign in again. Then press "
    "Retry failed."
)
NEEDS_GALLERY_DL = (
    "Pixiv links need gallery-dl, because yt-dlp can't read Pixiv. Open Advanced options and "
    "tick Use gallery-dl, you-get and Instaloader when they suit a link better."
)


def is_pixiv(host: str) -> bool:
    return any(host == s or host.endswith("." + s) for s in HOSTS)


# ------------------------------------------------------------------ sign in


def login_url() -> Tuple[str, str]:
    """Pixiv's sign-in page for the phone app, and the code verifier that
    exchange() needs afterwards."""
    verifier = secrets.token_urlsafe(32)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
    params = {
        "code_challenge": challenge.rstrip(b"=").decode("ascii"),
        "code_challenge_method": "S256",
        "client": "pixiv-android",
    }
    return f"{LOGIN_URL}?{urllib.parse.urlencode(params)}", verifier


def parse_code(text: str) -> Optional[str]:
    """The sign-in code in text, which can be the code alone, the
    pixiv://account/login?code=... link, or the callback?state=...&code=...
    address copied from the browser's developer tools. None if there's no
    code in it."""
    text = (text or "").strip().strip("'\"")
    if not text or len(text) > 4000:
        return None
    if "code=" in text:
        query = text.split("?", 1)[1] if "?" in text else text
        codes = urllib.parse.parse_qs(query).get("code")
        code = codes[0].strip() if codes else ""
    elif re.search(r"\s|/|\?|=", text):
        return None
    else:
        code = text
    return code if CODE_RE.fullmatch(code) else None


class SignInError(Exception):
    pass


def exchange(code: str, verifier: str, timeout: float = 30) -> Tuple[str, str]:
    """Swap a sign-in code for a refresh token. Returns the token and the
    Pixiv name it belongs to."""
    data = urllib.parse.urlencode({
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
        "code": code,
        "code_verifier": verifier,
        "grant_type": "authorization_code",
        "include_policy": "true",
        "redirect_uri": REDIRECT_URI,
    }).encode("ascii")
    req = urllib.request.Request(
        TOKEN_URL, data=data, method="POST",
        headers={"User-Agent": USER_AGENT, "Content-Type": "application/x-www-form-urlencoded"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
    except urllib.error.HTTPError as exc:
        body = exc.read()
        try:
            error = json.loads(body).get("error", "")
        except (ValueError, AttributeError):
            error = ""
        if error in ("invalid_grant", "invalid_request") or exc.code == 400:
            raise SignInError(
                "Pixiv didn't accept the code. Codes only work for about 30 seconds, "
                "so press Open Pixiv and sign in again."
            ) from None
        raise SignInError(f"Pixiv answered with error {exc.code}. Try again in a minute.") from None
    except (urllib.error.URLError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise SignInError(f"Couldn't reach Pixiv: {reason}") from None
    try:
        reply = json.loads(body)
    except ValueError:
        raise SignInError("Pixiv's answer wasn't readable. Try again in a minute.") from None
    reply = reply.get("response", reply) if isinstance(reply, dict) else {}
    token = reply.get("refresh_token") if isinstance(reply, dict) else None
    if not isinstance(token, str) or not token:
        raise SignInError("Pixiv's answer had no sign-in in it. Try again in a minute.")
    user = reply.get("user") if isinstance(reply.get("user"), dict) else {}
    name = str(user.get("name") or user.get("account") or "")
    return token, name


# -------------------------------------------------------------- saved token


def login_file() -> Path:
    return paths.config_dir() / "pixiv-login.json"


def save(token: str, name: str) -> None:
    """Save the token as a gallery-dl config file that only sets it, plus
    the account name for the window."""
    path = login_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {"extractor": {"pixiv": {"refresh-token": token}}, "clipclaw": {"pixiv-name": name}}
    tmp = path.with_name(path.name + ".tmp")
    # Only you can read it (on Windows the settings folder is already yours).
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, path)


def _load() -> dict:
    try:
        data = json.loads(login_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def signed_in() -> Optional[str]:
    """The Pixiv account name if there's a saved sign-in ("" if Pixiv
    didn't say), or None if there isn't one."""
    data = _load()
    try:
        token = data["extractor"]["pixiv"]["refresh-token"]
    except (KeyError, TypeError):
        return None
    if not isinstance(token, str) or not token:
        return None
    extra = data.get("clipclaw")
    name = extra.get("pixiv-name") if isinstance(extra, dict) else ""
    return name if isinstance(name, str) else ""


def config_for_gallery_dl() -> Optional[Path]:
    """The file to hand gallery-dl with -c, or None when not signed in."""
    return login_file() if signed_in() is not None else None


def sign_out() -> None:
    try:
        login_file().unlink()
    except FileNotFoundError:
        pass


def explain(error: str) -> Optional[str]:
    """Plain words for gallery-dl's Pixiv sign-in errors, or None."""
    if NO_TOKEN in error:
        return SIGN_IN_HELP
    if BAD_TOKEN in error:
        return EXPIRED_HELP
    return None


# ------------------------------------------ pixiv:// links (Windows only)
#
# While the sign-in window is open, ClipClaw is the program for pixiv://
# links, set in your own part of the registry (HKEY_CURRENT_USER, so no
# administrator rights). The browser starts a second, windowless ClipClaw
# with the link; that one writes the link to pixiv-callback.txt and quits,
# and the open window picks it up. The entry comes out again when the
# sign-in window closes. If another program already owns pixiv:// links,
# ClipClaw leaves it alone and you copy the code by hand instead.

CLASSES_KEY = r"Software\Classes\pixiv"


def callback_file() -> Path:
    return paths.config_dir() / "pixiv-callback.txt"


def handler_command() -> str:
    """The command the browser runs for a pixiv:// link. pythonw.exe so no
    console window flashes, and -I so nothing in the browser's current
    folder can stand in for ClipClaw's own modules."""
    exe = Path(sys.executable)
    windowless = exe.with_name("pythonw.exe")
    if windowless.is_file():
        exe = windowless
    return f'"{exe}" -I -m clipclaw {CALLBACK_ARG} "%1"'


def _winreg():
    import winreg  # Windows only

    return winreg


def _current_command(winreg) -> Optional[str]:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CLASSES_KEY + r"\shell\open\command") as key:
            value, _ = winreg.QueryValueEx(key, "")
            return str(value)
    except OSError:
        return None


def _key_exists(winreg) -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CLASSES_KEY):
            return True
    except OSError:
        return False


def register_handler() -> bool:
    """Make ClipClaw the program for pixiv:// links. False if it can't
    (not Windows, or another program has them)."""
    if paths.system() != "windows":
        return False
    try:
        winreg = _winreg()
        if _key_exists(winreg) and _current_command(winreg) != handler_command():
            return False
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, CLASSES_KEY) as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, "URL:Pixiv sign-in for ClipClaw")
            winreg.SetValueEx(key, "URL Protocol", 0, winreg.REG_SZ, "")
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, CLASSES_KEY + r"\shell\open\command") as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, handler_command())
        return True
    except OSError:
        return False


def unregister_handler() -> None:
    """Take ClipClaw off pixiv:// links, but only if it's ClipClaw's own
    entry."""
    if paths.system() != "windows":
        return
    try:
        winreg = _winreg()
        if _current_command(winreg) != handler_command():
            return
        for sub in (r"\shell\open\command", r"\shell\open", r"\shell", ""):
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, CLASSES_KEY + sub)
            except OSError:
                pass
    except OSError:
        pass


def handle_callback(argv) -> int:
    """Run by the browser for a pixiv:// link: hand the link to the open
    ClipClaw window and quit."""
    try:
        link = argv[argv.index(CALLBACK_ARG) + 1]
    except (ValueError, IndexError):
        return 1
    if not link.lower().startswith("pixiv:") or parse_code(link) is None:
        return 1
    path = callback_file()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(link, encoding="utf-8")
    except OSError:
        return 1
    return 0


def take_callback() -> Optional[str]:
    """The sign-in code the browser handed over, if there is one. Read
    once: the file is removed."""
    path = callback_file()
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None
    try:
        path.unlink()
    except OSError:
        pass
    return parse_code(text)
