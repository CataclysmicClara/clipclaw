"""The PyPI lookup that install-clipclaw.bat runs with Python.

The installer keeps that Python at the end of the batch file, after the
line "rem CC_LOOKUP_PY", because it runs before ClipClaw is installed and
can't import it. These tests run the same code the installer runs, and
check it picks the same release as the app's own update check.
"""

from __future__ import annotations

import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

from clipclaw import selfupdate

BAT = Path(__file__).parent.parent / "install-clipclaw.bat"
MARKER = "\nrem CC_LOOKUP_PY\n"
HOST = "https://files.pythonhosted.org/packages/aa/bb/"


def lookup_source() -> str:
    text = BAT.read_text(encoding="utf-8")
    text = text.replace("\r\n", "\n")
    assert text.count(MARKER) == 1
    return text.rpartition(MARKER)[2]


@pytest.fixture
def lookup():
    ns = {"__name__": "installer_lookup"}
    exec(compile(lookup_source(), str(BAT), "exec"), ns)
    ns["WAIT"] = 0
    return ns


def wheel(version, yanked=False, host=HOST):
    return {
        "packagetype": "bdist_wheel",
        "url": f"{host}clipclaw-{version}-py3-none-any.whl",
        "yanked": yanked,
    }


def sdist(version):
    return {"packagetype": "sdist", "url": f"{HOST}clipclaw-{version}.tar.gz", "yanked": False}


CASES = {
    "newest wins, by number not by text": (
        {"releases": {"0.2.9": [wheel("0.2.9")], "0.2.11": [wheel("0.2.11")], "0.2.10": [wheel("0.2.10")]}},
        "0.2.11",
    ),
    "yanked newest is skipped": (
        {"releases": {"0.2.10": [wheel("0.2.10")], "0.2.11": [wheel("0.2.11", yanked=True), sdist("0.2.11")]}},
        "0.2.10",
    ),
    "pre-release is skipped": (
        {"releases": {"0.2.10": [wheel("0.2.10")], "0.3.0rc1": [wheel("0.3.0rc1")]}},
        "0.2.10",
    ),
    "release with only an sdist is skipped": (
        {"releases": {"0.2.10": [wheel("0.2.10")], "0.2.11": [sdist("0.2.11")]}},
        "0.2.10",
    ),
    "wheel on another host is skipped": (
        {"releases": {"0.2.10": [wheel("0.2.10")], "0.2.11": [wheel("0.2.11", host="https://evil.example/")]}},
        "0.2.10",
    ),
    "no releases key falls back to info and urls": (
        {"info": {"version": "0.2.11"}, "urls": [sdist("0.2.11"), wheel("0.2.11")]},
        "0.2.11",
    ),
}


@pytest.mark.parametrize("name", list(CASES))
def test_installer_and_app_pick_the_same_release(lookup, name):
    data, version = CASES[name]
    got = lookup["pick_latest"](data)
    assert got == (version, f"{HOST}clipclaw-{version}-py3-none-any.whl")
    assert selfupdate.pick_latest(data) == got


def test_nothing_to_install(lookup):
    data = {"info": {"version": "0.2.11"}, "urls": [wheel("0.2.11", yanked=True)]}
    assert lookup["pick_latest"](data) is None
    with pytest.raises(ValueError):
        selfupdate.pick_latest(data)


def test_offered_release_is_used_without_asking_pypi(lookup, monkeypatch):
    monkeypatch.setenv("CLIPCLAW_OFFERED_VERSION", "0.2.11")
    monkeypatch.setenv("CLIPCLAW_OFFERED_WHEEL", wheel("0.2.11")["url"])

    def no_fetch():
        raise AssertionError("asked PyPI although the app passed a release")

    lookup["fetch"] = no_fetch
    assert lookup["lookup"]() == ("0.2.11", wheel("0.2.11")["url"])


@pytest.mark.parametrize(
    "version, url",
    [
        ("0.2.11", "https://evil.example/clipclaw-0.2.11-py3-none-any.whl"),
        ("0.2.11", HOST + "clipclaw-0.2.10-py3-none-any.whl"),
        ("0.2.11", HOST + "other-0.2.11-py3-none-any.whl"),
        ("0.2.11 x", HOST + "clipclaw-0.2.11 x-py3-none-any.whl"),
        ("", HOST + "clipclaw--py3-none-any.whl"),
    ],
)
def test_odd_offered_release_is_ignored(lookup, monkeypatch, version, url):
    monkeypatch.setenv("CLIPCLAW_OFFERED_VERSION", version)
    monkeypatch.setenv("CLIPCLAW_OFFERED_WHEEL", url)
    assert lookup["offered"]() is None


def test_lookup_retries_then_succeeds(lookup, monkeypatch):
    monkeypatch.delenv("CLIPCLAW_OFFERED_VERSION", raising=False)
    calls = []

    def flaky():
        calls.append(1)
        if len(calls) < 3:
            raise OSError("connection reset")
        return {"releases": {"0.2.11": [wheel("0.2.11")]}}

    lookup["fetch"] = flaky
    assert lookup["lookup"]() == ("0.2.11", wheel("0.2.11")["url"])
    assert len(calls) == 3


def test_lookup_gives_up_after_three_tries(lookup, monkeypatch, capsys):
    monkeypatch.delenv("CLIPCLAW_OFFERED_VERSION", raising=False)
    calls = []

    def down():
        calls.append(1)
        raise OSError("no route to host")

    lookup["fetch"] = down
    assert lookup["lookup"]() is None
    assert len(calls) == 3
    assert "try 3 of 3" in capsys.readouterr().err


def test_script_prints_version_and_url_on_stdout(tmp_path):
    """Run it the way the batch file does, with PyPI's JSON served from a file."""
    data = {"releases": {"0.2.11": [wheel("0.2.11")]}}
    src = tmp_path / "pypi.json"
    src.write_text(json.dumps(data))
    # urlopen accepts file: URLs, which keeps the test offline.
    env = {"CLIPCLAW_TEST_PYPI_JSON": src.as_uri(), "PYTHONSAFEPATH": "1", "SYSTEMROOT": "C:\\Windows"}
    code = (
        "import sys;exec(open(sys.argv[1],encoding='utf-8',errors='replace')"
        ".read().rpartition('\\nrem CC_LOOKUP_PY\\n')[2])"
    )
    proc = subprocess.run(
        [sys.executable, "-I", "-c", code, str(BAT)], capture_output=True, text=True, env=env, timeout=60
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.split() == ["0.2.11", wheel("0.2.11")["url"]]
    assert "Newest ClipClaw on PyPI: 0.2.11" in proc.stderr


def test_batch_runs_the_same_command_as_the_test():
    """If someone edits the batch line, this test should be edited too."""
    text = BAT.read_text(encoding="utf-8")
    assert "rpartition('\\nrem CC_LOOKUP_PY\\n')[2]" in text


def test_update_button_passes_the_offered_release(tmp_path, monkeypatch):
    envs = []
    monkeypatch.setattr(selfupdate, "installer_path", lambda: tmp_path / "src.bat")
    (tmp_path / "src.bat").write_text("@echo off\r\n")
    monkeypatch.setattr(selfupdate.tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr(selfupdate, "base_python", lambda: None)
    monkeypatch.setattr(selfupdate.subprocess, "Popen", lambda cmd, env, **kw: envs.append(env))
    monkeypatch.setattr(selfupdate.paths, "windows_tool", lambda name: name)
    url = wheel("0.2.11")["url"]
    selfupdate.launch_windows_installer("0.2.11", url)
    assert envs[0]["CLIPCLAW_OFFERED_VERSION"] == "0.2.11"
    assert envs[0]["CLIPCLAW_OFFERED_WHEEL"] == url
    # A wheel from anywhere else isn't passed, and stale values are cleared.
    monkeypatch.setenv("CLIPCLAW_OFFERED_VERSION", "0.0.1")
    selfupdate.launch_windows_installer("0.2.11", "https://evil.example/clipclaw-0.2.11-py3-none-any.whl")
    assert "CLIPCLAW_OFFERED_VERSION" not in envs[1]
    assert "CLIPCLAW_OFFERED_WHEEL" not in envs[1]


def test_update_button_drops_a_leftover_clipclaw_package(tmp_path, monkeypatch):
    """Older installers set CLIPCLAW_PACKAGE to the wheel they installed and
    then started ClipClaw from the same window, so the app inherited it. The
    next Update passed it back, and the installer reinstalled that version."""
    envs = []
    monkeypatch.setattr(selfupdate, "installer_path", lambda: tmp_path / "src.bat")
    (tmp_path / "src.bat").write_text("@echo off\r\n")
    monkeypatch.setattr(selfupdate.tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr(selfupdate, "base_python", lambda: None)
    monkeypatch.setattr(selfupdate.subprocess, "Popen", lambda cmd, env, **kw: envs.append(env))
    monkeypatch.setattr(selfupdate.paths, "windows_tool", lambda name: name)
    for name in selfupdate.INSTALLER_ONLY_VARS:
        monkeypatch.setenv(name, "leftover")
    monkeypatch.setenv("CLIPCLAW_PACKAGE", "clipclaw @ " + wheel("0.2.13")["url"])
    url = wheel("0.2.14")["url"]
    selfupdate.launch_windows_installer("0.2.14", url)
    for name in selfupdate.INSTALLER_ONLY_VARS:
        assert name not in envs[0]
    assert envs[0]["CLIPCLAW_OFFERED_VERSION"] == "0.2.14"
    assert envs[0]["CLIPCLAW_OFFERED_WHEEL"] == url


def test_installer_clears_its_settings_before_starting_clipclaw():
    """ClipClaw started from the installer window inherits its environment,
    so the installer's own settings must be cleared first."""
    text = BAT.read_text(encoding="utf-8").replace("\r\n", "\n")
    head = text.rpartition(MARKER)[0]
    start = head.index('start "" clipclaw')
    clear = head.rindex("do set \"%%v=\"", 0, start)
    cleared = head[head.rindex("for %%v in (", 0, clear):clear]
    for name in ("CLIPCLAW_PACKAGE", "CLIPCLAW_UPDATE", "CLIPCLAW_PY",
                 "CLIPCLAW_OFFERED_VERSION", "CLIPCLAW_OFFERED_WHEEL"):
        assert name in cleared
    # Nothing between the clearing and the start sets them again.
    assert "set \"CLIPCLAW" not in head[clear:start]


def test_installer_says_when_clipclaw_package_overrides_the_lookup():
    text = BAT.read_text(encoding="utf-8")
    assert "CLIPCLAW_PACKAGE is set, so installing exactly" in text
