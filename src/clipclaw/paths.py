"""Per-user folders for the tools, settings and downloads."""

from __future__ import annotations

import os
import platform
import sys
from pathlib import Path

APP_NAME = "clipclaw"


def system() -> str:
    """Return 'windows', 'macos' or 'linux'."""
    if sys.platform.startswith("win"):
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    return "linux"


def arch() -> str:
    """Return 'x64', 'arm64' or the raw machine name if it's something else."""
    machine = platform.machine().lower()
    if machine in ("x86_64", "amd64", "x64"):
        return "x64"
    if machine in ("arm64", "aarch64", "armv8", "armv8l"):
        return "arm64"
    return machine


def data_dir() -> Path:
    """Where downloaded tools live."""
    override = os.environ.get("CLIPCLAW_DATA_DIR")
    if override:
        return Path(override)
    sysname = system()
    if sysname == "windows":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    elif sysname == "macos":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / APP_NAME


def config_dir() -> Path:
    """Where settings.json lives."""
    override = os.environ.get("CLIPCLAW_CONFIG_DIR")
    if override:
        return Path(override)
    sysname = system()
    if sysname == "windows":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    elif sysname == "macos":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / APP_NAME


def bin_dir() -> Path:
    return data_dir() / "bin"


def exe_name(name: str) -> str:
    return name + ".exe" if system() == "windows" else name


def windows_tool(name: str) -> str:
    """Full path of a program in Windows' System32 folder, such as cmd.exe.

    Windows looks for a bare program name in the current folder before
    PATH, and ClipClaw's shortcut starts it in your profile folder. Naming
    the full path means a stray cmd.exe or taskkill.exe saved there can
    never run in its place.
    """
    root = os.environ.get("SystemRoot") or os.environ.get("windir") or r"C:\Windows"
    return str(Path(root) / "System32" / name)


def default_download_dir() -> Path:
    downloads = Path.home() / "Downloads"
    return downloads if downloads.is_dir() else Path.home()
