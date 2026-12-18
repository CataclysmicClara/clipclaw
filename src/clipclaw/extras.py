"""Install, update and run gallery-dl, you-get and Instaloader.

All three are Python programs, published on PyPI and nowhere else for
every system (gallery-dl has a Windows .exe, the others don't). So they
come from PyPI with pip, into a folder of their own next to the other
tools, and run with the same Python ClipClaw runs on.

* pip checks every file it downloads against the SHA-256 that PyPI
  publishes for it, so a tampered download is refused like a tool whose
  checksum doesn't match.
* pip runs with --isolated and PyPI's own address, so a pip.conf or a
  PIP_* setting can't point it anywhere else. --only-binary :all: means
  nothing is built from source, so no setup script ever runs.
* Every update installs into a new folder and swaps it in only once pip
  has finished, so a failed update leaves the working copy alone.

A version check is three small requests to PyPI's JSON API. pip only
runs when one of the three is missing or has a newer version.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional

from . import paths

Log = Callable[[str], None]

PYPI_INDEX = "https://pypi.org/simple"
PYPI_JSON = "https://pypi.org/pypi/{name}/json"


@dataclass(frozen=True)
class Extra:
    tool: str  # the name ClipClaw shows
    project: str  # the name on PyPI
    module: str  # what `python -m` runs
    # Install without its dependencies. you-get's only one is dukpy, a
    # compiled JavaScript engine it needs for YouTube alone, and ClipClaw
    # never sends YouTube links to you-get.
    no_deps: bool = False

    @property
    def dist(self) -> str:
        """The start of its .dist-info folder's name."""
        return re.sub(r"[-_.]+", "_", self.project).lower()


EXTRAS = (
    Extra("gallery-dl", "gallery-dl", "gallery_dl"),
    Extra("you-get", "you-get", "you_get", no_deps=True),
    Extra("Instaloader", "instaloader", "instaloader"),
)
EXTRA_TOOLS = tuple(e.tool for e in EXTRAS)
BY_TOOL = {e.tool: e for e in EXTRAS}

# Lets Instaloader read your sign-in from a browser (its --load-cookies).
# Best effort: if it won't install, Instaloader still works without it.
COOKIE_HELPER = "browser-cookie3"

# Runs one of them from lib_dir() with ClipClaw's own Python. sys.path
# starts with the current folder, which is lib_dir() itself (the folder
# Job._popen runs it in), and site.addsitedir reads its .pth files too,
# which pywin32 on Windows needs.
#
# you-get loads every one of its site modules on start, and its YouTube
# module quits the whole program, quietly and with exit code 0, when dukpy
# isn't there. ClipClaw installs you-get without dukpy (see Extra.no_deps)
# and never sends it YouTube links, so the launcher hands you-get an empty
# stand-in for dukpy. Without it you-get saves nothing for any link.
LAUNCHER = (
    "import runpy,site,sys,types;l=sys.argv[1];site.addsitedir(l);m=sys.argv[2];"
    "m=='you_get' and sys.modules.setdefault('dukpy',types.ModuleType('dukpy'));"
    "sys.argv=[m]+sys.argv[3:];runpy.run_module(m,run_name='__main__',alter_sys=True)"
)


def lib_dir() -> Path:
    return paths.data_dir() / "pylib"


def python_exe() -> Path:
    """The Python ClipClaw runs on. On Windows the Start menu shortcut
    runs pythonw.exe, which has no console; python.exe next to it is the
    same Python and gives pip and the downloaders working output."""
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe":
        console = exe.with_name("python.exe")
        if console.is_file():
            return console
    return exe


def installed_version(extra: Extra, lib: Optional[Path] = None) -> str:
    """The version installed in lib, or "" if it isn't there."""
    lib = lib or lib_dir()
    if not (lib / extra.module).is_dir():
        return ""
    for meta in sorted(lib.glob(f"{extra.dist}-*.dist-info")):
        if meta.name.split("-")[0].lower() != extra.dist:
            continue
        try:
            text = (meta / "METADATA").read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        match = re.search(r"^Version:\s*(\S+)", text, re.M)
        if match:
            return match.group(1)
    return ""


def available() -> Dict[str, Path]:
    """The ones that are installed: tool name -> lib folder."""
    lib = lib_dir()
    return {e.tool: lib for e in EXTRAS if installed_version(e, lib)}


def run_command(tool: str, args: List[str], lib: Optional[Path] = None) -> List[str]:
    """The command that runs tool with args. Run it in lib (see LAUNCHER)."""
    lib = lib or lib_dir()
    # -W: you-get imports its own __main__ early, and runpy warns about it.
    return [str(python_exe()), "-s", "-W", "ignore::RuntimeWarning:runpy", "-c", LAUNCHER, str(lib),
            BY_TOOL[tool].module, *args]


def latest_version(project: str) -> str:
    from .tools import TIMEOUT, _opener, _request

    with _opener().open(_request(PYPI_JSON.format(name=project)), timeout=TIMEOUT) as resp:
        return str(json.load(resp)["info"]["version"])


def pip_command(target: Path, packages: List[str], no_deps: bool = False) -> List[str]:
    cmd = [
        str(python_exe()), "-s", "-m", "pip", "install",
        "--isolated", "--index-url", PYPI_INDEX,
        "--disable-pip-version-check", "--no-input", "--no-warn-script-location",
        "--only-binary", ":all:", "--target", str(target),
    ]
    if no_deps:
        cmd.append("--no-deps")
    return cmd + ["--", *packages]


def _no_window() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _pip(target: Path, packages: List[str], no_deps: bool = False) -> None:
    proc = subprocess.run(
        pip_command(target, packages, no_deps),
        capture_output=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL,
        timeout=900, creationflags=_no_window(), cwd=str(target.parent),
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )
    if proc.returncode != 0:
        lines = [ln.strip() for ln in (proc.stderr or proc.stdout or "").splitlines() if ln.strip()]
        errors = [ln for ln in lines if ln.startswith("ERROR")] or lines
        raise RuntimeError(errors[-1] if errors else f"pip exited with code {proc.returncode}")


def has_pip() -> bool:
    try:
        return subprocess.run(
            [str(python_exe()), "-s", "-m", "pip", "--version"],
            capture_output=True, stdin=subprocess.DEVNULL, timeout=60, creationflags=_no_window(),
        ).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def install(log: Log) -> None:
    """Install the newest of all three into a new folder, then swap it in."""
    lib = lib_dir()
    lib.parent.mkdir(parents=True, exist_ok=True)
    new = lib.with_name(lib.name + ".new")
    old = lib.with_name(lib.name + ".old")
    for leftover in (new, old):
        shutil.rmtree(leftover, ignore_errors=True)
    new.mkdir()
    try:
        _pip(new, [e.project for e in EXTRAS if not e.no_deps])
        _pip(new, [e.project for e in EXTRAS if e.no_deps], no_deps=True)
        try:
            _pip(new, [COOKIE_HELPER])
        except Exception as exc:
            log(f"Instaloader can't read browser cookies on this computer ({exc}).")
        if lib.exists():
            os.replace(lib, old)
        os.replace(new, lib)
    except BaseException:
        shutil.rmtree(new, ignore_errors=True)
        raise
    shutil.rmtree(old, ignore_errors=True)


def update(log: Log, enabled: bool = True):
    """Check all three and install or update them. Returns ToolStatus
    entries by tool name, like tools.update_all."""
    from .tools import ToolStatus

    result: Dict[str, ToolStatus] = {}
    lib = lib_dir()
    if not enabled:
        for e in EXTRAS:
            version = installed_version(e, lib)
            result[e.tool] = ToolStatus(
                e.tool, None, version, "off", "Off: tick Use gallery-dl, you-get and Instaloader"
            )
        return result

    have = {e.tool: installed_version(e, lib) for e in EXTRAS}
    try:
        log("Checking gallery-dl, you-get and Instaloader...")
        latest = {e.tool: latest_version(e.project) for e in EXTRAS}
        if all(have[t] and have[t] == latest[t] for t in have):
            for e in EXTRAS:
                result[e.tool] = ToolStatus(e.tool, lib, have[e.tool], "ok", "Up to date")
            return result
        if not has_pip():
            raise RuntimeError("pip isn't installed for the Python ClipClaw runs on")
        log("Installing gallery-dl, you-get and Instaloader with pip...")
        try:
            install(log)
        except (OSError, subprocess.TimeoutExpired, RuntimeError) as first_error:
            log(f"pip failed ({first_error}), retrying...")
            install(log)
        for e in EXTRAS:
            version = installed_version(e, lib)
            verb = "Updated" if have[e.tool] else "Installed"
            log(f"{verb} {e.tool} {version}".rstrip())
            result[e.tool] = ToolStatus(e.tool, lib, version, "updated", verb)
    except Exception as exc:
        log(f"Could not update gallery-dl, you-get and Instaloader: {exc}")
        for e in EXTRAS:
            if have[e.tool]:
                result[e.tool] = ToolStatus(
                    e.tool, lib, have[e.tool], "error", "Update failed, using the copy already installed"
                )
            else:
                result[e.tool] = ToolStatus(e.tool, None, "", "error", str(exc))
    return result
