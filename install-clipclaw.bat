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
rem  Set CLIPCLAW_NONINTERACTIVE=1 to skip the prompts (used by CI), and
rem  CLIPCLAW_DESKTOP_SHORTCUT=1 with it to still get a desktop shortcut.
rem ============================================================
setlocal EnableExtensions EnableDelayedExpansion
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
rem PyPI's package index can lag a few minutes behind a new release, so
rem ask PyPI's JSON API for the newest wheel and install that file
rem directly. If that lookup fails, fall back to the plain package name.
if not defined CLIPCLAW_PACKAGE (
    for /f "delims=" %%u in ('call "!PY!" -c "import json,urllib.request as u; d=json.load(u.urlopen('https://pypi.org/pypi/clipclaw/json', timeout=30)); print([f['url'] for f in d['urls'] if f['packagetype']=='bdist_wheel'][0])" 2^>nul') do set "CLIPCLAW_PACKAGE=clipclaw @ %%u"
)
if not defined CLIPCLAW_PACKAGE set "CLIPCLAW_PACKAGE=clipclaw"
"!PY!" -m pipx install --force "!CLIPCLAW_PACKAGE!" --pip-args=--no-cache-dir
if errorlevel 1 goto fail
for /f "delims=" %%v in ('call "!PY!" -m pipx runpip clipclaw show clipclaw ^| findstr /b "Version:"') do echo ClipClaw %%v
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
