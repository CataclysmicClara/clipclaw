@echo off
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
rem  ClipClaw sets CLIPCLAW_UPDATE=1 when it runs this file to update itself.
rem  Set CLIPCLAW_NONINTERACTIVE=1 to skip the prompts (used by CI), and
rem  CLIPCLAW_DESKTOP_SHORTCUT=1 with it to still get a desktop shortcut.
rem ============================================================
setlocal EnableExtensions EnableDelayedExpansion
title ClipClaw installer
set "PY="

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

echo.
echo === Step 1 of 6: Python ===
call :find_python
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
rem  :validate_py  keeps PY only if it is a real file that runs and
rem  reports Python 3.10 or newer. Otherwise clears it.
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
rem The py launcher (classic installer or the Python install manager)
for %%c in ("py -3" "py") do (
    if not defined PY (
        for /f "delims=" %%p in ('%%~c -c "import sys;print(sys.executable) if sys.version_info>=(3,10) else None" 2^>nul') do set "PY=%%p"
    )
)
if defined PY goto :eof
rem python.exe on PATH. The Microsoft Store placeholder fails this test.
for /f "delims=" %%p in ('python -c "import sys;print(sys.executable) if sys.version_info>=(3,10) else None" 2^>nul') do set "PY=%%p"
if defined PY goto :eof
rem Standard install folders, newest first. Covers the classic
rem installer and the Python install manager's pythoncore folders.
for %%v in (314 313 312 311 310) do (
    if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python%%v\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python%%v\python.exe"
    if not defined PY if exist "%ProgramFiles%\Python%%v\python.exe" set "PY=%ProgramFiles%\Python%%v\python.exe"
)
if defined PY goto :eof
for %%v in (3.14 3.13 3.12 3.11 3.10) do (
    if not defined PY if exist "%LOCALAPPDATA%\Python\pythoncore-%%v-64\python.exe" set "PY=%LOCALAPPDATA%\Python\pythoncore-%%v-64\python.exe"
    if not defined PY if exist "%LOCALAPPDATA%\Python\pythoncore-%%v-arm64\python.exe" set "PY=%LOCALAPPDATA%\Python\pythoncore-%%v-arm64\python.exe"
)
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
