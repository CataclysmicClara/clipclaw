@echo off
if "%CLIPCLAW_DEBUG%"=="1" echo on
rem ============================================================
rem  ClipClaw installer for Windows
rem
rem  1. Finds Python 3.10+ or installs Python 3.14 with winget
rem  2. Installs pipx
rem  3. Installs (or updates) ClipClaw with pipx
rem  4. Adds pipx's app folder to your user PATH
rem  5. Downloads yt-dlp, ffmpeg, ffprobe and deno (about 150 MB)
rem  6. Adds ClipClaw to the Start menu, and to the desktop if you want
rem
rem  No admin rights needed. Safe to run again to update ClipClaw.
rem  ClipClaw sets CLIPCLAW_UPDATE=1 when it runs this file to update itself,
rem  and CLIPCLAW_PY to the Python its pipx copy was built with. That run
rem  does step 3 only, because everything else is already set up.
rem  It also sets CLIPCLAW_OFFERED_VERSION and CLIPCLAW_OFFERED_WHEEL to the
rem  release its update window showed, and step 3 installs that file.
rem  Set CLIPCLAW_NONINTERACTIVE=1 to skip the prompts (used by CI), and
rem  CLIPCLAW_DESKTOP_SHORTCUT=1 with it to still get a desktop shortcut.
rem ============================================================
rem Note this file's own path before delayed expansion is on, so a ! in
rem the path survives. Step 3 runs the Python at the end of this file.
setlocal EnableExtensions DisableDelayedExpansion
set "CC_SELF=%~f0"
setlocal EnableDelayedExpansion
title ClipClaw installer
set "PY="
set "CC_QUICK="
rem python -c and python -m put the current folder first on sys.path, and
rem this script works from your profile folder. Without this, a stray
rem json.py or platform.py saved there would be imported instead of the
rem real module. Python 3.11 and newer honour it.
set "PYTHONSAFEPATH=1"
rem cmd also looks in the current folder before PATH for commands such as
rem timeout, where and powershell. This stops a stray timeout.exe or
rem powershell.bat in your profile folder from running in their place.
set "NoDefaultCurrentDirectoryInExePath=1"

rem Work from the user's profile folder. When this file runs from a network
rem share (\\server\share), cmd can't use that as the current folder and
rem falls back to C:\Windows. Nothing below uses relative paths.
set "SCRIPT_DIR=%~dp0"
cd /d "%USERPROFILE%"
if "%SCRIPT_DIR:~0,2%"=="\\" (
    echo Running from a network share. The UNC path message above is harmless.
)

if "%CLIPCLAW_UPDATE%"=="1" (
    echo Updating ClipClaw. Waiting for the app to close...
    timeout /t 3 /nobreak >nul
)
if "%CLIPCLAW_UPDATE%"=="1" goto quick_update

:full_install
echo.
echo === Step 1 of 6: Python ===
call :find_python
if defined PY goto have_python

echo Python 3.10 or newer was not found. Installing Python 3.14 with winget...
where winget >nul 2>nul
if errorlevel 1 (
    echo winget is not available on this PC.
    goto python_help
)
rem winget can fail with a large negative exit code, for example when
rem Group Policy disables it. "if errorlevel 1" treats negative codes as
rem success, so compare the exact value instead.
set "PY_INSTALL_OK="
call winget install --exact --id Python.Python.3.14 --scope user --silent --accept-package-agreements --accept-source-agreements
if !errorlevel! equ 0 set "PY_INSTALL_OK=1"
if not defined PY_INSTALL_OK (
    echo Python 3.14 install did not finish. Trying Python 3.13...
    call winget install --exact --id Python.Python.3.13 --scope user --silent --accept-package-agreements --accept-source-agreements
    if !errorlevel! equ 0 set "PY_INSTALL_OK=1"
)
rem The new install is not on this window's PATH yet, so look in the
rem standard folders directly. Only a Python we can find counts.
call :find_python
if defined PY goto have_python
if not defined PY_INSTALL_OK (
    echo The Python install failed.
    goto python_help
)
echo.
echo winget says Python was installed, but this window can't see it yet.
echo Close this window and run install-clipclaw.bat again.
goto fail

:have_python
for /f "delims=" %%v in ('call "!PY!" -c "import platform;print(platform.python_version())"') do set "PYVER=%%v"
echo Using Python !PYVER! at "!PY!"

"!PY!" -c "import tkinter" >nul 2>nul
if errorlevel 1 (
    echo.
    echo This Python was installed without tkinter, which ClipClaw needs for its window.
    echo Re-run the Python installer, choose Modify, and tick "tcl/tk and IDLE".
    goto fail
)

echo.
echo === Step 2 of 6: pipx ===
"!PY!" -m pip install --user --upgrade --disable-pip-version-check --no-warn-script-location pipx
if errorlevel 1 (
    echo pip could not install pipx. Trying to set up pip first...
    "!PY!" -m ensurepip --upgrade
    "!PY!" -m pip install --user --upgrade --disable-pip-version-check --no-warn-script-location pipx
    if errorlevel 1 goto fail
)

echo.
echo === Step 3 of 6: ClipClaw ===
:install_clipclaw
rem CLIPCLAW_PACKAGE (set by CI or by hand) installs exactly that. Say so,
rem because it skips the PyPI lookup and can pin an old version.
if defined CLIPCLAW_PACKAGE (
    echo CLIPCLAW_PACKAGE is set, so installing exactly: !CLIPCLAW_PACKAGE!
    "!PY!" -m pipx install --force "!CLIPCLAW_PACKAGE!" --pip-args=--no-cache-dir
    if errorlevel 1 goto fail
    goto clipclaw_installed
)
rem pip's package index can lag several minutes behind a new release, but
rem PyPI's JSON release list doesn't. The Python at the end of this file
rem reads that list (or takes the release the Update button offered) and
rem prints the version and its wheel's URL. Installing that file directly
rem skips the index. Its messages go to the window, not into CC_VER.
set "CC_VER="
set "CC_WHEEL="
for /f "tokens=1,2" %%a in ('call "!PY!" -c "import sys;exec(open(sys.argv[1],encoding='utf-8',errors='replace').read().rpartition('\nrem CC_LOOKUP_PY\n')[2])" "!CC_SELF!"') do (
    set "CC_VER=%%a"
    set "CC_WHEEL=%%b"
)
if not defined CC_WHEEL goto install_from_index
echo Installing ClipClaw !CC_VER! from PyPI...
"!PY!" -m pipx install --force "clipclaw @ !CC_WHEEL!" --pip-args=--no-cache-dir
if not errorlevel 1 goto clipclaw_installed
echo The download didn't work. Trying again in 10 seconds...
timeout /t 10 /nobreak >nul
"!PY!" -m pipx install --force "clipclaw @ !CC_WHEEL!" --pip-args=--no-cache-dir
if not errorlevel 1 goto clipclaw_installed
echo That didn't work either. Trying pip's package index instead.

:install_from_index
if not defined CC_VER echo Couldn't read PyPI's release list, so installing from pip's package index.
"!PY!" -m pipx install --force clipclaw --pip-args=--no-cache-dir
if errorlevel 1 goto fail

:clipclaw_installed
set "CC_GOT="
for /f "tokens=2" %%v in ('call "!PY!" -m pipx runpip clipclaw show clipclaw ^| findstr /b "Version:"') do set "CC_GOT=%%v"
echo ClipClaw !CC_GOT! is installed.
rem Only the index fallback can give an older version than PyPI listed.
if defined CC_VER if not "!CC_GOT!"=="!CC_VER!" (
    echo PyPI lists ClipClaw !CC_VER!, but pip's package index gave !CC_GOT!.
    echo The index can be a few minutes behind a new release.
    echo Run this installer again in 10 minutes to get !CC_VER!.
)
if defined CC_QUICK goto quick_finish

echo.
echo === Step 4 of 6: PATH ===
"!PY!" -m pipx ensurepath
rem Also make it work in this window straight away.
for /f "delims=" %%d in ('call "!PY!" -m pipx environment --value PIPX_BIN_DIR') do set "PIPX_BIN=%%d"
if defined PIPX_BIN set "PATH=!PIPX_BIN!;!PATH!"

echo.
echo === Step 5 of 6: yt-dlp, ffmpeg, ffprobe and deno ===
echo Downloading the tools ClipClaw uses. This takes a minute the first time.
for /f "delims=" %%d in ('call "!PY!" -m pipx environment --value PIPX_LOCAL_VENVS') do set "VENVS=%%d"
set "CCPY=!VENVS!\clipclaw\Scripts\python.exe"
if not exist "!CCPY!" (
    echo Could not find ClipClaw's Python at "!CCPY!".
    echo ClipClaw will download the tools itself when it first opens.
) else (
    "!CCPY!" -c "from clipclaw import tools; r = tools.update_all(); [print('  %%-8s %%s' %% (n, s.version or s.message)) for n, s in r.tools.items()]; raise SystemExit(0 if r.ready else 1)"
    if errorlevel 1 (
        echo Some tools did not download. ClipClaw will try again when it opens.
    )
)

echo.
echo === Step 6 of 6: Shortcuts ===
set "CCEXE="
if defined PIPX_BIN if exist "!PIPX_BIN!\clipclaw.exe" set "CCEXE=!PIPX_BIN!\clipclaw.exe"
if not defined CCEXE (
    echo Skipped: clipclaw.exe was not found in the pipx folder.
    goto shortcuts_done
)
rem The claw icon ships inside the package (ClipClaw 0.1.2 and later).
set "CCICO="
if exist "!CCPY!" (
    for /f "delims=" %%i in ('call "!CCPY!" -c "import clipclaw, os; print(os.path.join(os.path.dirname(clipclaw.__file__), 'assets', 'icon.ico'))"') do set "CCICO=%%i"
)
if defined CCICO if not exist "!CCICO!" set "CCICO="

call :make_shortcut Programs "the Start menu"

set "WANT_DESKTOP=N"
rem When updating, leave the desktop alone. An existing shortcut still works.
if "%CLIPCLAW_UPDATE%"=="1" goto shortcuts_done
if "%CLIPCLAW_NONINTERACTIVE%"=="1" (
    if "%CLIPCLAW_DESKTOP_SHORTCUT%"=="1" set "WANT_DESKTOP=Y"
) else (
    choice /c YN /m "Create a desktop shortcut"
    if not errorlevel 2 set "WANT_DESKTOP=Y"
)
if "!WANT_DESKTOP!"=="Y" call :make_shortcut Desktop "your desktop"
:shortcuts_done

:finish
where clipclaw >nul 2>nul
if errorlevel 1 (
    echo.
    echo ClipClaw is installed, but the clipclaw command isn't on PATH in this window.
    echo Open it from the Start menu, or open a new terminal window and type: clipclaw
    goto done
)

echo.
echo ============================================================
echo  ClipClaw is installed.
echo  Open it from the Start menu, or type clipclaw in a new terminal.
echo ============================================================
echo.
if "%CLIPCLAW_NONINTERACTIVE%"=="1" goto done
choice /c YN /m "Start ClipClaw now"
rem Either answer is the last thing the installer needs, so close the window
rem straight away instead of pausing for another key press.
if errorlevel 2 exit /b 0
rem ClipClaw inherits this window's environment. Clear the installer's own
rem settings first: a CLIPCLAW_PACKAGE passed on to the app would reach the
rem next update and reinstall the same version.
for %%v in (CLIPCLAW_PACKAGE CLIPCLAW_UPDATE CLIPCLAW_PY CLIPCLAW_OFFERED_VERSION CLIPCLAW_OFFERED_WHEEL CLIPCLAW_TEST_PYPI_JSON CLIPCLAW_TEST_NO_PYTHON CLIPCLAW_DEBUG) do set "%%v="
start "" clipclaw
exit /b 0

rem ------------------------------------------------------------
rem  quick_update: what the Update button in ClipClaw runs.
rem  Python, pipx, PATH and the shortcuts are already in place, and
rem  ClipClaw checks yt-dlp, ffmpeg, ffprobe and deno itself every time
rem  it opens, so only step 3 is needed. If pipx can't be found, fall
rem  back to the full install.
rem ------------------------------------------------------------
:quick_update
rem Read it with delayed expansion so a ! in the path survives.
set "PY=!CLIPCLAW_PY!"
call :validate_py
if not defined PY call :find_python
if not defined PY goto quick_fallback
"!PY!" -m pipx --version >nul 2>nul
if errorlevel 1 goto quick_fallback
set "CC_QUICK=1"
echo.
echo === Updating ClipClaw ===
echo Using Python at "!PY!"
goto install_clipclaw

:quick_fallback
echo pipx wasn't found, so running the full install instead.
goto full_install

:quick_finish
rem Put pipx's app folder on this window's PATH so "Start ClipClaw now"
rem finds clipclaw.exe. Your user PATH already has it from the first install.
for /f "delims=" %%d in ('call "!PY!" -m pipx environment --value PIPX_BIN_DIR') do set "PIPX_BIN=%%d"
if defined PIPX_BIN set "PATH=!PIPX_BIN!;!PATH!"
goto finish

rem ------------------------------------------------------------
rem  find_python: sets PY to the full path of a Python 3.10+
rem ------------------------------------------------------------
:find_python
rem Every candidate is checked by :validate_py, because a launcher with no
rem Python behind it can print text such as "Python 3 not found" instead
rem of a path.
set "PY="
rem Test hook: pretend no Python is installed (used by CI).
if "%CLIPCLAW_TEST_NO_PYTHON%"=="1" goto :eof
rem The py launcher (classic installer or the Python install manager)
for %%c in ("py -3" "py") do (
    if not defined PY (
        for /f "delims=" %%p in ('%%~c -c "import sys;print(sys.executable) if sys.version_info>=(3,10) else None" 2^>nul') do set "PY=%%p"
        call :validate_py
    )
)
if defined PY goto :eof
rem python.exe on PATH. The Microsoft Store placeholder fails this test.
for /f "delims=" %%p in ('python -c "import sys;print(sys.executable) if sys.version_info>=(3,10) else None" 2^>nul') do set "PY=%%p"
call :validate_py
if defined PY goto :eof
rem Standard install folders, newest first. Covers the classic
rem installer and the Python install manager's pythoncore folders.
for %%v in (316 315 314 313 312 311 310) do (
    if not defined PY (
        set "PY=%LOCALAPPDATA%\Programs\Python\Python%%v\python.exe"
        call :validate_py
    )
    if not defined PY (
        set "PY=%ProgramFiles%\Python%%v\python.exe"
        call :validate_py
    )
)
if defined PY goto :eof
for %%v in (3.16 3.15 3.14 3.13 3.12 3.11 3.10) do (
    if not defined PY (
        set "PY=%LOCALAPPDATA%\Python\pythoncore-%%v-64\python.exe"
        call :validate_py
    )
    if not defined PY (
        set "PY=%LOCALAPPDATA%\Python\pythoncore-%%v-arm64\python.exe"
        call :validate_py
    )
)
goto :eof

rem ------------------------------------------------------------
rem  validate_py: keep PY only if it is a real file that runs and
rem  reports Python 3.10 or newer. Otherwise clear it.
rem ------------------------------------------------------------
:validate_py
if not defined PY goto :eof
if not exist "!PY!" (
    set "PY="
    goto :eof
)
"!PY!" -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
if !errorlevel! neq 0 set "PY="
goto :eof

:make_shortcut
rem  %1 = special folder name for GetFolderPath, %2 = description
set "SC_FOLDER=%~1"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$s = (New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath($env:SC_FOLDER) + '\ClipClaw.lnk'); $s.TargetPath = $env:CCEXE; $s.WorkingDirectory = $env:USERPROFILE; $s.Description = 'Download videos with yt-dlp'; if ($env:CCICO) { $s.IconLocation = $env:CCICO + ',0' }; $s.Save()"
if errorlevel 1 (echo Could not add a shortcut to %~2.) else (echo Added a ClipClaw shortcut to %~2.)
goto :eof

:python_help
echo.
echo ============================================================
echo  Python couldn't be installed automatically.
echo.
echo  1. Open Software Center from the Start menu.
echo  2. Search for Python, then install Python 3.10 or newer.
echo  3. When it's finished, run install-clipclaw.bat again.
echo.
echo  No Software Center on this PC? Get Python from
echo  https://www.python.org/downloads/ instead.
echo ============================================================
reg query "HKCR\softwarecenter" >nul 2>nul
if not errorlevel 1 (
    echo Opening Software Center...
    start "" "softwarecenter:Page=AvailableSoftware"
)
goto fail

:fail
echo.
echo Installation did not complete. Scroll up to see what went wrong.
if not "%CLIPCLAW_NONINTERACTIVE%"=="1" pause
exit /b 1

:done
echo.
if not "%CLIPCLAW_NONINTERACTIVE%"=="1" pause
exit /b 0

rem ------------------------------------------------------------
rem  Everything below the next line is Python, not batch. cmd never
rem  gets here, because every path above ends with exit /b. Step 3 runs
rem  it with Python to find the newest ClipClaw on PyPI.
rem ------------------------------------------------------------
rem CC_LOOKUP_PY
# Prints "VERSION WHEEL_URL" on one line, or nothing if no release could
# be found. Messages for the person watching go to stderr, which shows in
# the installer window. tests/test_installer_lookup.py runs this code.
import json
import os
import re
import sys
import time
import urllib.request

PYPI_JSON = "https://pypi.org/pypi/clipclaw/json"
WHEEL_HOST = "https://files.pythonhosted.org/"
TRIES = 3
WAIT = 5


def say(message):
    print(message, file=sys.stderr)


def version_key(version):
    """(0, 2, 11) for "0.2.11". Pre-releases and odd strings give None."""
    if not re.fullmatch(r"\d+(\.\d+)*", version or ""):
        return None
    return tuple(int(p) for p in version.split("."))


def wheel_url(files):
    for f in files or []:
        url = f.get("url") or ""
        if f.get("packagetype") == "bdist_wheel" and not f.get("yanked") and url.startswith(WHEEL_HOST):
            return url
    return ""


def pick_latest(data):
    """Newest final release with a wheel that isn't yanked, as
    (version, url). Same rules as pick_latest in clipclaw/selfupdate.py."""
    best = None
    for version, files in (data.get("releases") or {}).items():
        key = version_key(version)
        url = wheel_url(files)
        if key and url and (best is None or key > best[0]):
            best = (key, version, url)
    if best:
        return best[1], best[2]
    version = (data.get("info") or {}).get("version") or ""
    url = wheel_url(data.get("urls"))
    if version_key(version) and url:
        return version, url
    return None


def offered():
    """The release ClipClaw's Update button offered, if it passed a sane one."""
    version = os.environ.get("CLIPCLAW_OFFERED_VERSION", "").strip()
    url = os.environ.get("CLIPCLAW_OFFERED_WHEEL", "").strip()
    name = url.rsplit("/", 1)[-1]
    if version_key(version) and url.startswith(WHEEL_HOST) and name.startswith("clipclaw-" + version + "-") and name.endswith(".whl"):
        return version, url
    return None


def fetch():
    # Test hook: CI points this at an address that refuses connections.
    url = os.environ.get("CLIPCLAW_TEST_PYPI_JSON") or PYPI_JSON
    request = urllib.request.Request(url, headers={"User-Agent": "clipclaw-installer"})
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.load(response)


def lookup():
    found = offered()
    if found:
        say("Installing the version ClipClaw offered: " + found[0])
        return found
    for attempt in range(1, TRIES + 1):
        try:
            found = pick_latest(fetch())
        except Exception as exc:
            say("Couldn't read PyPI's release list (try %d of %d): %s" % (attempt, TRIES, exc))
        else:
            if found:
                say("Newest ClipClaw on PyPI: " + found[0])
                return found
            say("PyPI's release list has no ClipClaw wheel to install.")
            return None
        if attempt < TRIES:
            time.sleep(WAIT)
    return None


if __name__ == "__main__":
    found = lookup()
    if found:
        print(found[0] + " " + found[1])
