"""Download and update yt-dlp, ffmpeg, ffprobe and deno.

Every tool comes from its official release channel:

* yt-dlp:  github.com/yt-dlp/yt-dlp releases (standalone builds)
* deno:    github.com/denoland/deno releases
* ffmpeg and ffprobe on Windows and Linux: github.com/yt-dlp/FFmpeg-Builds
  (the builds yt-dlp's maintainers recommend)
* ffmpeg and ffprobe on macOS: ffmpeg.martin-riedl.de (signed, notarized
  builds for Apple Silicon and Intel)

To decide whether an update is needed we follow the download URL's redirects
without downloading anything. The redirect target changes whenever a new
build is published, so it works as a version key. The key of the installed
copy is kept in manifest.json next to the binaries.

yt-dlp's checksum file is also checked against yt-dlp's OpenPGP signature
(see pgpverify.py), so a tampered release page can't hand us a matching
checksum for a tampered binary. Every redirect must stay on HTTPS.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import ssl
import stat
import subprocess
import tarfile
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional

from . import __version__, extras, paths, pgpverify

TOOLS = ("yt-dlp", "ffmpeg", "ffprobe", "deno")
# gallery-dl, you-get and Instaloader come from PyPI instead (see extras.py).
SHOWN_TOOLS = TOOLS + extras.EXTRA_TOOLS

USER_AGENT = f"clipclaw/{__version__} (+https://pypi.org/project/clipclaw/)"
TIMEOUT = 30

Log = Callable[[str], None]
Progress = Callable[[str, int, int], None]  # (label, done_bytes, total_bytes)


# --------------------------------------------------------------------------
# Package definitions
# --------------------------------------------------------------------------


@dataclass
class Package:
    """One downloadable file that provides one or more tools."""

    key: str
    url: str
    archive: str  # "none", "zip" or "tar"
    members: Dict[str, str]  # file name inside the download -> tool name
    checksum_kind: str  # "sibling", "suffix" or "fixed"
    checksum_arg: str
    checksum_required: bool = True
    # Use the first redirect target as the version key and as the base for
    # the checksum URL. Right for GitHub "latest" links that redirect to a
    # tagged release.
    pin_first_hop: bool = True
    # Suffix of a detached OpenPGP signature of the checksum file, checked
    # against the key pinned in pgpverify. Empty means no signature.
    checksum_signature: str = ""

    @property
    def provides(self) -> List[str]:
        return list(self.members.values())


def _ytdlp_asset(sysname: str, cpu: str) -> Optional[str]:
    table = {
        ("windows", "x64"): "yt-dlp.exe",
        ("windows", "arm64"): "yt-dlp_arm64.exe",
        ("macos", "x64"): "yt-dlp_macos",
        ("macos", "arm64"): "yt-dlp_macos",
        ("linux", "x64"): "yt-dlp_linux",
        ("linux", "arm64"): "yt-dlp_linux_aarch64",
    }
    return table.get((sysname, cpu))


def _deno_triple(sysname: str, cpu: str) -> Optional[str]:
    table = {
        ("windows", "x64"): "x86_64-pc-windows-msvc",
        ("windows", "arm64"): "aarch64-pc-windows-msvc",
        ("macos", "x64"): "x86_64-apple-darwin",
        ("macos", "arm64"): "aarch64-apple-darwin",
        ("linux", "x64"): "x86_64-unknown-linux-gnu",
        ("linux", "arm64"): "aarch64-unknown-linux-gnu",
    }
    return table.get((sysname, cpu))


def packages_for(sysname: str, cpu: str) -> List[Package]:
    """Return the packages to install on this platform."""
    exe = ".exe" if sysname == "windows" else ""
    pkgs: List[Package] = []

    asset = _ytdlp_asset(sysname, cpu)
    if asset:
        pkgs.append(
            Package(
                key="yt-dlp",
                url=f"https://github.com/yt-dlp/yt-dlp/releases/latest/download/{asset}",
                archive="none",
                members={asset: "yt-dlp"},
                checksum_kind="sibling",
                checksum_arg="SHA2-256SUMS",
                checksum_signature=".sig",
            )
        )

    triple = _deno_triple(sysname, cpu)
    if triple:
        name = f"deno-{triple}.zip"
        pkgs.append(
            Package(
                key="deno",
                url=f"https://github.com/denoland/deno/releases/latest/download/{name}",
                archive="zip",
                members={"deno" + exe: "deno"},
                checksum_kind="suffix",
                checksum_arg=".sha256sum",
            )
        )

    if sysname == "macos":
        mac_cpu = {"x64": "amd64", "arm64": "arm64"}.get(cpu)
        if mac_cpu:
            for tool in ("ffmpeg", "ffprobe"):
                pkgs.append(
                    Package(
                        key=tool,
                        url=(
                            "https://ffmpeg.martin-riedl.de/redirect/latest/"
                            f"macos/{mac_cpu}/release/{tool}.zip"
                        ),
                        archive="zip",
                        members={tool: tool},
                        checksum_kind="suffix",
                        checksum_arg=".sha256",
                    )
                )
    else:
        build = {
            ("windows", "x64"): ("win64", "zip"),
            ("windows", "arm64"): ("winarm64", "zip"),
            ("linux", "x64"): ("linux64", "tar.xz"),
            ("linux", "arm64"): ("linuxarm64", "tar.xz"),
        }.get((sysname, cpu))
        if build:
            target, ext = build
            name = f"ffmpeg-master-latest-{target}-gpl.{ext}"
            pkgs.append(
                Package(
                    key="ffmpeg",
                    url=f"https://github.com/yt-dlp/FFmpeg-Builds/releases/latest/download/{name}",
                    archive="zip" if ext == "zip" else "tar",
                    members={"ffmpeg" + exe: "ffmpeg", "ffprobe" + exe: "ffprobe"},
                    checksum_kind="fixed",
                    checksum_arg=(
                        "https://github.com/yt-dlp/FFmpeg-Builds/releases/"
                        "latest/download/checksums.sha256"
                    ),
                    pin_first_hop=False,
                )
            )
    return pkgs


# --------------------------------------------------------------------------
# Status reporting
# --------------------------------------------------------------------------


@dataclass
class ToolStatus:
    name: str
    path: Optional[Path] = None
    version: str = ""
    state: str = "missing"  # "ok", "updated", "missing", "error", "system", "off"
    message: str = ""


@dataclass
class UpdateResult:
    tools: Dict[str, ToolStatus] = field(default_factory=dict)

    @property
    def ready(self) -> bool:
        return all(self.tools.get(t) and self.tools[t].path for t in ("yt-dlp", "ffmpeg", "ffprobe"))


# --------------------------------------------------------------------------
# Networking helpers
# --------------------------------------------------------------------------


def _ssl_context() -> ssl.SSLContext:
    cafile = os.environ.get("SSL_CERT_FILE")
    if cafile and os.path.exists(cafile):
        return ssl.create_default_context(cafile=cafile)
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        return None


def _require_https(url: str) -> None:
    if urllib.parse.urlsplit(url).scheme.lower() != "https":
        raise urllib.error.URLError(f"refusing a redirect away from HTTPS: {url}")


class _HttpsOnlyRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        _require_https(urllib.parse.urljoin(req.full_url, newurl))
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _opener(follow_redirects: bool = True) -> urllib.request.OpenerDirector:
    handlers = [urllib.request.HTTPSHandler(context=_ssl_context())]
    handlers.append(_HttpsOnlyRedirect() if follow_redirects else _NoRedirect())
    return urllib.request.build_opener(*handlers)


def _request(url: str, method: str = "GET") -> urllib.request.Request:
    return urllib.request.Request(url, method=method, headers={"User-Agent": USER_AGENT})


def resolve_redirects(url: str, max_hops: int = 8) -> List[str]:
    """Return the chain of URLs reached from url (url itself first).

    The final entry has its ETag or Last-Modified appended after a '#' when
    the server sends one, so the result can be used as a version key.
    """
    opener = _opener(follow_redirects=False)
    chain = [url]
    current = url
    for _ in range(max_hops):
        try:
            try:
                resp = opener.open(_request(current, "HEAD"), timeout=TIMEOUT)
            except urllib.error.HTTPError as head_err:
                if head_err.code in (301, 302, 303, 307, 308):
                    raise
                # Some servers only redirect on GET (the macOS ffmpeg build
                # server answers HEAD with 404). Retry with GET; the body is
                # never read past the headers.
                resp = opener.open(_request(current, "GET"), timeout=TIMEOUT)
        except urllib.error.HTTPError as err:
            if err.code in (301, 302, 303, 307, 308) and err.headers.get("Location"):
                current = urllib.parse.urljoin(current, err.headers["Location"])
                _require_https(current)
                chain.append(current)
                continue
            if err.code in (403, 405) and current != url:
                # Some CDNs refuse HEAD on signed URLs. The URL itself is
                # already a good enough key.
                return chain
            raise
        with resp:
            tag = resp.headers.get("ETag") or resp.headers.get("Last-Modified")
        if tag:
            chain[-1] = chain[-1] + "#" + tag.strip('"')
        return chain
    raise RuntimeError(f"Too many redirects for {url}")


def _strip_query(url: str) -> str:
    parts = urllib.parse.urlsplit(url)
    fragment = parts.fragment
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, "", fragment))


def version_key(pkg: Package, chain: List[str]) -> str:
    if pkg.pin_first_hop and len(chain) > 1:
        return _strip_query(chain[1].split("#")[0])
    return _strip_query(chain[-1])


def _fetch_bytes(url: str) -> bytes:
    with _opener().open(_request(url), timeout=TIMEOUT) as resp:
        return resp.read(2_000_000)


def download(url: str, dest: Path, label: str, progress: Optional[Progress] = None) -> str:
    """Download url to dest and return its SHA-256 hex digest."""
    digest = hashlib.sha256()
    with _opener().open(_request(url), timeout=TIMEOUT) as resp, open(dest, "wb") as out:
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = resp.read(256 * 1024)
            if not chunk:
                break
            out.write(chunk)
            digest.update(chunk)
            done += len(chunk)
            if progress:
                progress(label, done, total)
    return digest.hexdigest()


def expected_checksum(pkg: Package, chain: List[str]) -> Optional[str]:
    """Look up the published SHA-256 for this package, or None if unknown."""
    if pkg.pin_first_hop and len(chain) > 1:
        base = _strip_query(chain[1].split("#")[0])
    else:
        base = pkg.url
    filename = urllib.parse.unquote(base.rsplit("/", 1)[-1])
    if pkg.checksum_kind == "sibling":
        sums_url = base.rsplit("/", 1)[0] + "/" + pkg.checksum_arg
    elif pkg.checksum_kind == "suffix":
        sums_url = base + pkg.checksum_arg
    else:
        sums_url = pkg.checksum_arg
    raw = _fetch_bytes(sums_url)
    if pkg.checksum_signature:
        signature = _fetch_bytes(sums_url + pkg.checksum_signature)
        try:
            pgpverify.verify_detached(raw, signature)
        except pgpverify.SignatureError as exc:
            raise RuntimeError(f"checksum file signature check failed: {exc}") from exc
    return parse_checksum(raw.decode("utf-8", "replace"), filename)


def parse_checksum(text: str, filename: str) -> Optional[str]:
    """Find the SHA-256 for filename in a sums file.

    Handles 'HASH  name', 'HASH *name', a bare hash and PowerShell's
    Get-FileHash output.
    """
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    for line in lines:
        parts = line.split()
        if len(parts) >= 2 and parts[-1].lstrip("*") == filename:
            if re.fullmatch(r"[0-9a-fA-F]{64}", parts[0]):
                return parts[0].lower()
    # A file for a single download: a bare hash, or PowerShell's
    # Get-FileHash list output (deno's Windows builds use that).
    hashes = set(h.lower() for h in re.findall(r"\b[0-9a-fA-F]{64}\b", text))
    if len(hashes) == 1:
        return hashes.pop()
    return None


# --------------------------------------------------------------------------
# Install helpers
# --------------------------------------------------------------------------


def _extract(pkg: Package, archive: Path, dest_dir: Path) -> Dict[str, Path]:
    """Pull the wanted files out of the download into dest_dir.

    Only the named files are written, by base name, so paths inside the
    archive can never escape dest_dir.
    """
    found: Dict[str, Path] = {}
    if pkg.archive == "none":
        (src_name, tool), = pkg.members.items()
        target = dest_dir / paths.exe_name(tool)
        shutil.copyfile(archive, target)
        found[tool] = target
        return found

    if pkg.archive == "zip":
        with zipfile.ZipFile(archive) as zf:
            for info in zf.infolist():
                base = info.filename.rsplit("/", 1)[-1]
                if not info.is_dir() and base in pkg.members:
                    tool = pkg.members[base]
                    target = dest_dir / paths.exe_name(tool)
                    with zf.open(info) as src, open(target, "wb") as dst:
                        shutil.copyfileobj(src, dst)
                    found[tool] = target
    elif pkg.archive == "tar":
        with tarfile.open(archive) as tf:
            for member in tf:
                base = member.name.rsplit("/", 1)[-1]
                if member.isfile() and base in pkg.members:
                    tool = pkg.members[base]
                    target = dest_dir / paths.exe_name(tool)
                    src = tf.extractfile(member)
                    if src is None:
                        continue
                    with src, open(target, "wb") as dst:
                        shutil.copyfileobj(src, dst)
                    found[tool] = target
    missing = set(pkg.provides) - set(found)
    if missing:
        raise RuntimeError(f"{', '.join(sorted(missing))} not found in {pkg.url}")
    return found


def _make_executable(path: Path) -> None:
    if paths.system() == "windows":
        return
    mode = path.stat().st_mode
    path.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    if paths.system() == "macos":
        subprocess.run(
            ["xattr", "-d", "com.apple.quarantine", str(path)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )


def _no_window() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)


def tool_version(tool: str, path: Path) -> str:
    """Run the tool and return a short version string."""
    flag = "-version" if tool in ("ffmpeg", "ffprobe") else "--version"
    try:
        out = subprocess.run(
            [str(path), flag],
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            stdin=subprocess.DEVNULL,
            timeout=30,
            creationflags=_no_window(),
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return ""
    first = out.strip().splitlines()[0] if out.strip() else ""
    if tool in ("ffmpeg", "ffprobe"):
        match = re.search(r"version (\S+)", first)
        return match.group(1) if match else first
    if tool == "deno":
        match = re.search(r"deno (\S+)", first)
        return match.group(1) if match else first
    return first


def _manifest_path() -> Path:
    return paths.data_dir() / "manifest.json"


def _load_manifest() -> dict:
    """The version key of each installed package. Anything unreadable or
    odd counts as nothing installed, so those packages download again."""
    try:
        data = json.loads(_manifest_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {k: v for k, v in data.items() if isinstance(v, dict) and isinstance(v.get("key"), str)}


def _save_manifest(data: dict) -> None:
    path = _manifest_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _search_path(tool: str) -> Optional[Path]:
    """Find tool on PATH, looking only in absolute folders.

    shutil.which on Windows checks the current folder first, and an empty
    or relative PATH entry means the current folder on any system. The
    current folder is often the user's profile or Downloads, so a stray
    yt-dlp.exe there must not win.
    """
    name = paths.exe_name(tool)
    for entry in os.environ.get("PATH", "").split(os.pathsep):
        entry = entry.strip().strip('"')
        if not entry or not os.path.isabs(entry):
            continue
        candidate = Path(entry) / name
        if candidate.is_file() and (paths.system() == "windows" or os.access(candidate, os.X_OK)):
            return candidate
    return None


def find_tool(tool: str) -> Optional[Path]:
    """Our managed copy if present, otherwise whatever is on PATH."""
    local = paths.bin_dir() / paths.exe_name(tool)
    if local.is_file():
        return local
    return _search_path(tool)


# --------------------------------------------------------------------------
# Main entry point
# --------------------------------------------------------------------------


def update_all(
    log: Log = print, progress: Optional[Progress] = None, extras_enabled: bool = True
) -> UpdateResult:
    """Check every tool and install or update the ones that are out of date.

    extras_enabled: also gallery-dl, you-get and Instaloader. Off, they're
    left as they are and reported as "off"."""
    sysname, cpu = paths.system(), paths.arch()
    bindir = paths.bin_dir()
    bindir.mkdir(parents=True, exist_ok=True)
    manifest = _load_manifest()
    result = UpdateResult()
    covered = set()

    for pkg in packages_for(sysname, cpu):
        covered.update(pkg.provides)
        targets = [bindir / paths.exe_name(t) for t in pkg.provides]
        installed = all(p.is_file() for p in targets)
        old_key = manifest.get(pkg.key, {}).get("key")
        try:
            log(f"Checking {pkg.key}...")
            chain = resolve_redirects(pkg.url)
            key = version_key(pkg, chain)
            if installed and key == old_key:
                for tool, path in zip(pkg.provides, targets):
                    result.tools[tool] = ToolStatus(
                        tool, path, tool_version(tool, path), "ok", "Up to date"
                    )
                continue

            log(f"Downloading {pkg.key}...")
            try:
                _install(pkg, chain, bindir, log, progress)
            except (OSError, TimeoutError) as first_error:
                # One retry for flaky connections (timeouts, resets).
                log(f"{pkg.key} download failed ({first_error}), retrying...")
                _install(pkg, chain, bindir, log, progress)
            manifest[pkg.key] = {"key": key}
            _save_manifest(manifest)
            for tool, path in zip(pkg.provides, targets):
                version = tool_version(tool, path)
                verb = "Updated" if installed else "Installed"
                log(f"{verb} {tool} {version}".rstrip())
                result.tools[tool] = ToolStatus(tool, path, version, "updated", verb)
        except Exception as exc:  # network down, bad checksum, disk full...
            log(f"Could not update {pkg.key}: {exc}")
            for tool, path in zip(pkg.provides, targets):
                fallback = path if path.is_file() else find_tool(tool)
                if fallback:
                    result.tools[tool] = ToolStatus(
                        tool,
                        fallback,
                        tool_version(tool, fallback),
                        "error",
                        "Update failed, using the copy already installed",
                    )
                else:
                    result.tools[tool] = ToolStatus(tool, None, "", "error", str(exc))

    # Platforms without an official build (for example 32-bit ARM Linux)
    # fall back to whatever the system package manager installed.
    for tool in TOOLS:
        if tool in covered:
            continue
        path = find_tool(tool)
        if path:
            result.tools[tool] = ToolStatus(
                tool, path, tool_version(tool, path), "system", "Using the system copy"
            )
        else:
            result.tools[tool] = ToolStatus(
                tool, None, "", "missing", f"No build for {sysname}/{cpu}. Install it yourself."
            )
    result.tools.update(extras.update(log, extras_enabled))
    return result


def _install(
    pkg: Package, chain: List[str], bindir: Path, log: Log, progress: Optional[Progress]
) -> None:
    expected = None
    try:
        expected = expected_checksum(pkg, chain)
    except Exception as exc:
        if pkg.checksum_required:
            raise RuntimeError(f"could not fetch checksum: {exc}") from exc
    if expected is None and pkg.checksum_required:
        raise RuntimeError("no published checksum found")
    if expected is None:
        log(f"No checksum published for {pkg.key}, relying on HTTPS only")

    # Download the exact URL we resolved so the file matches the checksum.
    url = chain[1].split("#")[0] if pkg.pin_first_hop and len(chain) > 1 else pkg.url
    with tempfile.TemporaryDirectory(prefix="clipclaw-", dir=bindir.parent) as tmp:
        tmpdir = Path(tmp)
        archive = tmpdir / "download"
        actual = download(url, archive, pkg.key, progress)
        if expected and actual != expected:
            raise RuntimeError(f"checksum mismatch (expected {expected[:12]}..., got {actual[:12]}...)")
        staged = tmpdir / "staged"
        staged.mkdir()
        files = _extract(pkg, archive, staged)
        for tool, src in files.items():
            _make_executable(src)
            final = bindir / paths.exe_name(tool)
            os.replace(src, final)
