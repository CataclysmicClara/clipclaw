"""Check PyPI for a newer ClipClaw and update to it.

Windows runs the bundled install-clipclaw.bat in its own window, because
clipclaw.exe is locked while the app is running. The app quits so the
installer can replace it, and the installer offers to start it again.
Started this way, the installer only reinstalls ClipClaw with pipx and
skips the Python, pipx, PATH, tools and shortcut steps.

macOS and Linux upgrade in place with pip in the environment ClipClaw runs
from (a pipx venv, a virtualenv or a user install), then restart the app.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path
from typing import Callable, Optional, Tuple

from . import __version__, paths

PYPI_JSON = "https://pypi.org/pypi/clipclaw/json"


def parse_version(text: str) -> Optional[Tuple[int, ...]]:
    """'0.1.2' -> (0, 1, 2). Pre-releases and odd strings give None."""
    if not re.fullmatch(r"\d+(\.\d+)*", text.strip()):
        return None
    return tuple(int(p) for p in text.strip().split("."))


def is_newer(latest: str, current: str = __version__) -> bool:
    a, b = parse_version(latest), parse_version(current)
    return bool(a and b and a > b)


WHEEL_HOST = "https://files.pythonhosted.org/"


def _wheel_url(files) -> str:
    """URL of the first wheel in files that isn't yanked, or ""."""
    for f in files or []:
        url = f.get("url") or ""
        if f.get("packagetype") == "bdist_wheel" and not f.get("yanked") and url.startswith(WHEEL_HOST):
            return url
    return ""


def pick_latest(data: dict) -> Tuple[str, str]:
    """(version, wheel_url) of the newest release in PyPI's JSON.

    Skips pre-releases and yanked files, and any release with no wheel.
    install-clipclaw.bat has its own copy of this (it runs before ClipClaw
    is installed), and tests/test_installer_lookup.py checks they agree.
    Raises ValueError if no release fits.
    """
    best: Optional[Tuple[Tuple[int, ...], str, str]] = None
    for version, files in (data.get("releases") or {}).items():
        key = parse_version(version)
        url = _wheel_url(files)
        if key and url and (best is None or key > best[0]):
            best = (key, version, url)
    if best:
        return best[1], best[2]
    # PyPI may stop sending "releases" one day. "urls" lists the files of
    # the version in "info", which PyPI already picks without yanked ones.
    version = (data.get("info") or {}).get("version") or ""
    url = _wheel_url(data.get("urls"))
    if parse_version(version) and url:
        return version, url
    raise ValueError("PyPI lists no ClipClaw release with a wheel")


def fetch_latest() -> Tuple[str, str]:
    """Return (version, wheel_url) of the newest release on PyPI."""
    from .tools import _opener, _request  # reuse the certifi-aware opener

    with _opener().open(_request(PYPI_JSON), timeout=10) as resp:
        data = json.load(resp)
    return pick_latest(data)


def status() -> Tuple[str, Optional[str], Optional[str]]:
    """(state, newest version, wheel_url). state is "newer", "current",
    "error" (offline, PyPI down or anything odd) or "off" (turned off with
    CLIPCLAW_NO_SELF_UPDATE). Never raises."""
    if os.environ.get("CLIPCLAW_NO_SELF_UPDATE"):
        return "off", None, None
    try:
        version, wheel = fetch_latest()
    except Exception:
        return "error", None, None
    return ("newer" if is_newer(version) else "current"), version, wheel


def check() -> Optional[Tuple[str, str]]:
    """(version, wheel_url) if a newer release exists, else None.

    Never raises: offline, PyPI down or anything odd means no prompt.
    """
    state, version, wheel = status()
    return (version, wheel) if state == "newer" and version and wheel else None


# --------------------------------------------------------------------------
# Windows: hand over to the installer
# --------------------------------------------------------------------------


def installer_path() -> Path:
    return Path(__file__).with_name("assets") / "install-clipclaw.bat"


# Settings meant for someone running install-clipclaw.bat by hand or in CI.
# The installer used to start ClipClaw from its own window, so the app
# could inherit them, and an older installer set CLIPCLAW_PACKAGE itself.
# A leftover CLIPCLAW_PACKAGE made every Update reinstall the same old
# version, so the Update button never passes these on.
INSTALLER_ONLY_VARS = (
    "CLIPCLAW_PACKAGE",
    "CLIPCLAW_TEST_PYPI_JSON",
    "CLIPCLAW_TEST_NO_PYTHON",
    "CLIPCLAW_NONINTERACTIVE",
    "CLIPCLAW_DESKTOP_SHORTCUT",
)


def launch_windows_installer(version: str = "", wheel: str = "") -> None:
    """Copy the installer out of the package (pipx is about to replace the
    package folder) and start it in a new console window.

    version and wheel are the release the update offer showed. The installer
    installs that file instead of asking PyPI again, so it can't get an
    older answer than the one the app just got.
    """
    src = installer_path()
    if not src.is_file():
        raise RuntimeError("The installer isn't bundled with this copy of ClipClaw.")
    dst = Path(tempfile.gettempdir()) / "install-clipclaw.bat"
    shutil.copyfile(src, dst)
    env = os.environ.copy()
    for name in INSTALLER_ONLY_VARS:
        env.pop(name, None)
    env["CLIPCLAW_UPDATE"] = "1"
    py = base_python()
    if py:
        env["CLIPCLAW_PY"] = str(py)
    else:
        env.pop("CLIPCLAW_PY", None)
    if parse_version(version or "") and (wheel or "").startswith(WHEEL_HOST):
        env["CLIPCLAW_OFFERED_VERSION"] = version
        env["CLIPCLAW_OFFERED_WHEEL"] = wheel
    else:
        env.pop("CLIPCLAW_OFFERED_VERSION", None)
        env.pop("CLIPCLAW_OFFERED_WHEEL", None)
    subprocess.Popen(
        installer_command(dst),
        env=env,
        cwd=str(Path.home()),
        creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0),
        close_fds=True,
    )


def base_python() -> Optional[Path]:
    """The python.exe that built ClipClaw's pipx venv, or None.

    The installer runs pipx with this Python so it can skip looking for one.
    A venv's pyvenv.cfg names the folder of the Python it was made from
    (home = ...). We point at python.exe rather than pythonw.exe so the
    installer window shows pipx's output.
    """
    try:
        text = (Path(sys.prefix) / "pyvenv.cfg").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    for line in text.splitlines():
        key, sep, value = line.partition("=")
        if sep and key.strip().lower() == "home" and value.strip():
            exe = Path(value.strip()) / "python.exe"
            return exe if exe.is_file() else None
    return None


def installer_command(bat: Path) -> str:
    """The command line that runs bat in its own console window.

    Given as one string on purpose. /s makes cmd strip only the outer pair
    of quotes and keep the rest as typed, so a temp folder path containing
    &, ( or ) (from a username such as "Tom&Jerry") can't break the
    command. A list would be quoted only when the path has spaces.
    """
    return f'"{paths.windows_tool("cmd.exe")}" /d /s /c ""{bat}""'


def _safe_path_env() -> dict:
    """Environment for a child Python that ignores the current folder.

    python -m puts the current folder first on sys.path, so a stray
    json.py or pip/ folder there would be imported. PYTHONSAFEPATH turns
    that off (Python 3.11 and newer; 3.10 ignores it).
    """
    env = os.environ.copy()
    env["PYTHONSAFEPATH"] = "1"
    return env


# --------------------------------------------------------------------------
# macOS and Linux: pip upgrade in place
# --------------------------------------------------------------------------


def pip_upgrade(wheel_url: str, log: Callable[[str], None]) -> None:
    spec = f"clipclaw @ {wheel_url}" if wheel_url else "clipclaw"
    cmd = [sys.executable, "-m", "pip", "install", "--upgrade", "--no-cache-dir",
           "--disable-pip-version-check", spec]
    if sys.prefix == sys.base_prefix:
        # Not in a venv, so ClipClaw was installed with pip install --user.
        cmd.insert(4, "--user")
    log("Running: " + " ".join(cmd))
    proc = subprocess.run(cmd, capture_output=True, text=True, env=_safe_path_env())
    for line in (proc.stdout + proc.stderr).splitlines()[-8:]:
        log(line)
    if proc.returncode != 0:
        raise RuntimeError(
            "pip could not update ClipClaw. Update it yourself with: pipx upgrade clipclaw"
        )


def restart() -> None:
    """Start a fresh copy of the app in place of this one."""
    os.execve(sys.executable, [sys.executable, "-m", "clipclaw"], _safe_path_env())


def update_method() -> str:
    return "installer" if paths.system() == "windows" else "pip"
