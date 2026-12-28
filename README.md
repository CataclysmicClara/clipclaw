<img src="https://raw.githubusercontent.com/CataclysmicClara/clipclaw/main/docs/icon.png" width="96" alt="ClipClaw icon">

# ClipClaw

A small desktop app for downloading videos with [yt-dlp](https://github.com/yt-dlp/yt-dlp). It runs on Windows, macOS and Linux, and every time you open it, it checks for new versions of yt-dlp, ffmpeg, ffprobe and deno and installs any updates. Links that suit another tool better go to [gallery-dl](https://github.com/mikf/gallery-dl) (picture galleries), [Instaloader](https://github.com/instaloader/instaloader) (Instagram) or [you-get](https://github.com/soimort/you-get) (some Chinese video sites), which ClipClaw keeps up to date too.

Only download videos you have the right to download. Respect each site's terms and copyright law where you live.

## Install

**Windows, easiest:** download [install-clipclaw.bat](https://github.com/CataclysmicClara/clipclaw/raw/main/install-clipclaw.bat) and double-click it. It installs Python if you don't have it, then pipx and ClipClaw, sets up your PATH, downloads the tools and adds a Start menu shortcut. Run it again any time to update ClipClaw.

**Any system:** you need Python 3.10 or newer.

```
pipx install clipclaw
```

or

```
pip install clipclaw
```

Then run `clipclaw` (or `python -m clipclaw`).

The first launch downloads about 150 MB of tools, plus about 25 MB for gallery-dl, you-get and Instaloader, so give it a minute or two. Later launches only check for updates, which takes a few seconds.

**Linux:** tkinter isn't always installed with Python. If you get `No module named tkinter`, install it with your package manager, for example `sudo apt install python3-tk` on Debian or Ubuntu, or `sudo dnf install python3-tkinter` on Fedora.

## Using it

1. Paste one or more video links, one per line. The grey name beside each link is the tool that will download it.
2. Pick a folder to save to.
3. Choose your options and press **Download**.

Press **Guide** at the top right of the window for the full user guide, with a picture of every option. You can also read it here: [docs/guide/guide.md](docs/guide/guide.md).

The list of tools and their versions is hidden behind **Show tools and versions**. While it's hidden, a red flag next to the button names any tool that's missing, and an amber flag names one that couldn't update or a newer ClipClaw.

The status line under the buttons shows the progress of the current step with a time left: downloading, cutting a clip and converting. With several links it starts with `[3/12]`. A live recording shows the time and size so far instead, and the bar moves back and forth.

The log box says in plain words what yt-dlp is doing, for example "Asking YouTube which formats it offers, posing as its Samsung TV app" instead of "Downloading tv samsung player API JSON". Warnings and errors always show as yt-dlp wrote them. Tick **Show yt-dlp's own messages** under the log to see the original lines. Bug reports always include the original lines, whichever view you have on.

### Options

| Option | Default | What it does |
| --- | --- | --- |
| Convert to 1080p50 (MP4) | On | Downloads the best stream up to 1080p and re-encodes it to 1920x1080 at 50 fps, H.264 video with AAC audio. Videos that aren't 16:9 get black bars instead of being cropped or stretched. |
| Vertical videos: Rotate | Selected | Only applies when converting. Turns portrait videos 90 degrees clockwise so they fill the landscape frame. |
| Vertical videos: Pillarbox | | Keeps portrait videos upright in the middle of the frame with black bars on both sides. |
| Highest quality available | Selected | Only applies when conversion is off. Gets the best video and audio streams, whatever the format. This is often WebM or MKV. |
| Highest available MP4 | | Only applies when conversion is off. Gets the best MP4 stream. If a site has no MP4, it downloads the best format and remuxes it to MP4. |
| Use the graphics card when it can | On | Only applies when converting or burning in subtitles. Converts with the graphics card's video encoder if this computer has one that works (see below), which is several times faster than the CPU. |
| Audio only: MP3 / M4A | Off, MP3 | Saves just the sound. MP3 is the highest VBR quality. M4A keeps the site's AAC audio as it is when there is one, so nothing is re-encoded. Turns conversion off. |
| Live stream | Off | Records a live stream as MPEG-TS until it ends or you press **Stop recording** (see below). Not saved: it's off every time the app opens. The choices that fold out under it are saved. |
| Start recording: From now / From the start | From now | Only applies to live streams. From the start passes `--live-from-start`. |
| Wait until it starts (checks every 30 seconds) | Off | Only applies to live streams. Passes `--wait-for-video 30-30`. |
| Convert with ffmpeg when it ends | Off | Only applies to live streams. Converts the `.ts` recording once it ends, following the options above it. |
| Split into blocks of [10] minutes | Off, 10 | Only applies to live streams. Saves the recording as numbered blocks of about that many minutes (1 to 720), which join back with nothing missing or repeated (see below). |
| Save the blocks as MP4 | On | Only applies to blocks. Copies each finished block into an MP4 (`-c copy`, nothing re-encoded) with its timestamps starting at 0. Unticked, the blocks stay MPEG-TS. |
| Also join the blocks into one file when it ends | Off | Only applies to blocks. Once every block is finished, copies them one after the other into one more file with ffmpeg's concat demuxer (`-c copy`). The blocks are kept (see below). |
| Convert leftover recordings (button) | | Finds live recordings in the Save to folder that stopped before they were converted, and converts them (see below). |
| Audio language | Original language | Picks the audio track in that language when a video has more than one, for example a YouTube video with dubbed audio. If a video has no track in that language, you get the original audio and the log says so. Also applies to Audio only. |
| Burn in subtitles | Off, English | Draws the subtitles in that language into the picture, so they show in every player. This re-encodes the video (see below). If a video has no subtitles in that language, it's saved without them and the log says so. Not available with Audio only. |
| Use auto-generated captions if needed | On | Only applies when burning in subtitles. Uses the site's automatic captions (on YouTube, also automatic translations) when there are no proper subtitles in that language. |
| Download whole playlists and channels | Off | Downloads every video in a playlist or channel link. With it off, a link like `watch?v=...&list=...` gets only that one video. |
| Use gallery-dl, you-get and Instaloader when they suit a link better | On | Sends picture galleries, Instagram and some Chinese video sites to the tool that suits them, and hands a link on when yt-dlp can't get it (see below). Off, every link goes to yt-dlp and those three aren't checked for updates. |
| Use cookies from | Off, Firefox | Lets yt-dlp use your sign-in from a browser (see below). The box is off every time the app opens. The browser you picked last time is remembered. |
| Sign in to Pixiv (button) | Not signed in | Gets the one-time Pixiv sign-in gallery-dl needs for Pixiv links (see [Pixiv sign-in](#pixiv-sign-in)). The note beside it says whether you're signed in. |
| Only part of the video | Off | Downloads only the part between the two times (see below). Not saved: it's off and blank every time the app opens. |

**Live stream** sits in the main options, above **Show advanced options**. Everything from **Audio language** down is under **Show advanced options**, which opens the section and makes the window taller. Nothing above it moves and the window doesn't get wider: see [Window layout](#window-layout). While it's closed, the text next to the button lists any of those options that are on, so a hidden setting never changes a download by surprise. A long list wraps instead of widening the window. ClipClaw remembers whether you left it open.

Your settings are saved and come back next time you open the app.

### Audio language and subtitles

The language lists start with common languages. To see what one video actually has, paste its link and press **Find this video's languages**. The log lists its audio tracks and subtitles, and they move to the top of both lists, marked "in this video". With several links in the box, only the first is looked up. The language you pick applies to every link in the batch.

A language also matches its regional versions: **Spanish (es)** finds `es-419` (Latin America) and `es-ES` audio and subtitles too.

Burned-in subtitles are part of the picture, so they can't be turned off afterwards. ClipClaw re-encodes the video with them:

- With **Convert to 1080p50** on, the subtitles go in during the conversion, so it costs no extra time. The file is called `My video [abc123] [1080p50] [en subs].mp4`.
- With conversion off, the video is re-encoded once more at its own size and frame rate, and the audio is copied as it is. The file is called `My video [abc123] [en subs].mp4`, or `.mkv` for a WebM download.

Both use the graphics card when **Use the graphics card when it can** is on. With **Only part of the video**, the subtitles are moved to line up with the clip.

YouTube's auto-generated captions scroll, with each line shown twice. ClipClaw tidies them so each line shows once.

### Retry failed

If some links in a batch fail, the status line says how many and **Retry failed (N)** lights up. Pressing it puts only the failed links back in the box and downloads them again. With playlists on, that means only the videos that failed, not the whole playlist.

### Only part of the video

Tick **Only part of the video**, then type a start and an end time as seconds (`90`), `m:ss` (`1:30`) or `h:mm:ss` (`1:02:03`). Leave the start blank to begin at 0:00, or the end blank to go to the end. The times apply to every link in the batch. While the box is unticked, the time fields are greyed out and ignored.

The cut is exact to the frame, which means yt-dlp re-encodes the clip. The file name gets the times added, for example `My video [abc123] [1m00s-2m30s].mp4`, so a clip never replaces the full video or another clip. With conversion off and **Highest quality available**, clips are saved as MKV with H.264, because re-encoding to WebM (VP9) is very slow.

When **Use the graphics card when it can** is on, the clip is cut with the same graphics card encoder as the 1080p50 conversion (see below), even with conversion off. If none works, or the graphics card fails on that clip, ClipClaw cuts it again on the CPU with x264. Audio-only clips never use the graphics card.

Re-encoding a long or high-resolution clip on the CPU takes a while, sometimes longer than the clip itself on an older PC. While it runs, the status line shows "Cutting the clip" with a percentage and the time left. If yt-dlp can't tell how long the video is, it shows how much of the clip is done instead.

### Live streams

Tick **Live stream** and its choices fold out under it. They line up with the option columns above, and their grey notes wrap to the width those options already take, so the window only gets taller: nothing above moves and the window doesn't get wider. ClipClaw then passes these to yt-dlp:

| Choice | yt-dlp option |
| --- | --- |
| Always | `--hls-use-mpegts --fixup never` |
| From the start | `--live-from-start` |
| Wait until it starts | `--wait-for-video 30-30` |

`--hls-use-mpegts` is always on and has no tick box. MPEG-TS plays even when the recording is cut off, so a stopped recording, a dropped connection or a crash never leaves a broken file. `--fixup never` stops yt-dlp turning the TS into an MP4 when the stream ends, and ClipClaw leaves out `-x`, `--remux-video`, `--download-sections` and the subtitle options for the same reason. The format choice follows the main options, but AV1 video is skipped when there's another choice, because yt-dlp saves AV1 live streams as MP4 instead of TS (Twitch offers AV1). `--wait-for-video 30-30` sets the shortest and longest wait both to 30 seconds, so yt-dlp checks every 30 seconds even when the site says the stream starts hours from now. While it waits, the countdown goes to the status line, and the lookups that find nothing are left out of the log.

The recording goes straight into the Save to folder, not the hidden temp folder, so it's never deleted. ClipClaw finds it from yt-dlp's `[download] Destination:` lines, however the recording ends:

- **The stream ends.** yt-dlp finishes as usual.
- **Stop recording.** The Cancel button says **Stop recording** while yt-dlp records or waits. It stops yt-dlp and ffmpeg the same way Cancel does (`taskkill /T /F` on Windows, SIGTERM to the process group elsewhere), then keeps yt-dlp's `.part` file. The rest of the batch is skipped.
- **The connection drops.** yt-dlp exits with an error. ClipClaw keeps the file and logs the error, and the link doesn't count as failed, so Retry failed never records it again.
- **Cancel or closing the window.** The recording is kept and the log names it, but it isn't converted. **Convert leftover recordings** converts it later.

Every kept file is renamed for what it holds: an MPEG-TS file ends in `.ts`, whatever yt-dlp called it. **From the start** on YouTube records the video and audio separately and yt-dlp joins them when the stream ends. If you stop it first, ClipClaw joins them itself into an MKV with ffmpeg (`-c copy`), or keeps them as two files if ffmpeg can't.

With **Convert with ffmpeg when it ends** ticked, ClipClaw converts the recording once it's kept:

| Main options | Result |
| --- | --- |
| Audio only, MP3 | `-c:a libmp3lame -q:a 0` |
| Audio only, M4A | `-c:a copy`, or AAC at 192 kbit/s if the audio isn't AAC |
| Convert to 1080p50 | the usual 1080p50 conversion, on the graphics card when it can |
| Neither | `-c copy` into an MP4 with `+faststart` |

The recording is deleted once the converted file is in place. If the conversion fails or is cancelled, the recording stays.

#### Blocks

With **Split into blocks of [N] minutes** ticked, ffmpeg's segment muxer cuts the recording into `Title [id] 001.part.ts`, `Title [id] 002.part.ts` and so on. For 10-minute blocks:

```
ffmpeg -i pipe:0 -map 0:v? -map 0:a? -c copy -f segment -segment_time 600 -segment_start_number 1 "Title [id] %03d.part.ts"
```

Nothing is re-encoded. The segment muxer starts a new block at the first video keyframe once the time is up, so each block starts cleanly and runs a few seconds over or under (live streams send a keyframe every 2 to 4 seconds). Every packet goes into exactly one block and keeps the stream's own timestamps.

The muxer cuts every stream at the point where the keyframe is *stored*, though, and with B-frames video is stored a little ahead of when it's shown. So each `.part.ts` block starts with a few hundredths of a second of sound from before its first picture (about 0.05 to 0.08 s with x264's usual settings). Laid end to end on a timeline, that leaves a small gap at every join. So each block is then *finished* (`Job._finish_block`), still without re-encoding:

1. The first picture's time `V` is read with ffprobe, for this block and the next.
2. The sound is picked by when it plays, from this block and the start of the next one, read as one input:
   ```
   ffmpeg -copyts -i "concat:Title [id] 002.part.ts|Title [id] 003.part.ts" -map 0:a -c copy -ss V2 -to V3 -f nut sound.nut
   ```
   Each AAC frame lands in the block whose pictures it plays with, so the sound starts with the first picture, at most one AAC frame (21 ms) later.
3. The pictures are moved so the first is at 0, and joined with that sound:
   ```
   ffmpeg -copyts -itsoffset -V2 -i "Title [id] 002.part.ts" -i sound.nut -map 0:v -map 1:a -c copy -movie_timescale 90000 -movflags +faststart "Title [id] 002.mp4"
   ```
   The MP4 muxer turns MPEG-TS's ADTS AAC into MP4's own form with `aac_adtstoasc` by itself. The small gap before the sound goes in the MP4's edit list. `-movie_timescale 90000` keeps that exact, since the default timescale counts in milliseconds.
4. The `.part.ts` block is deleted. If the sound can't be lined up, the block is copied as it was cut. If even that fails, it's kept as `Title [id] 002.ts`.

With **Save the blocks as MP4** unticked, step 3 writes `.ts` instead. `tests/test_live.py` lays the finished blocks end to end by their pictures, as an editor does, and checks that every picture and every AAC frame from the first picture on is there once, that each block starts on a keyframe, and that the sound of each block starts where the last block's sound ended. A real recording through yt-dlp, with B-frames, joined to the frame and to the sample at every block.

- **From now:** yt-dlp writes the recording to its output (`-o -`) instead of a file, and `_BlockSaver` in `downloader.py` passes it on to ffmpeg, so blocks are saved while the stream records. yt-dlp's messages go to stderr then, including its ffmpeg's progress (`-progress pipe:2`). ffmpeg starts once the first bytes arrive, when yt-dlp has written the stream's name (`--print-to-file "before_dl:%(title)S [%(id)S]"`, where `S` makes each part safe in a file name). `_BlockFinisher` finishes each block in a thread of its own once the block after it has 1 MiB on disk, so the MP4s appear while the stream records. Stop recording and a dropped connection stop yt-dlp; ffmpeg then reads to the end and closes the last block properly, and the rest are finished. Cancel stops at once and leaves any unfinished blocks as `.part.ts`.
- **From the start:** recorded into one file as usual, then cut into blocks with the same command reading that file. Each block's sound is picked from that whole file, then the file is deleted. YouTube sends the video and audio of these separately, and yt-dlp can only join them into a file, not into its output. If ffmpeg can't cut it, the recording is kept whole.

A `%` in a title is doubled for the segment muxer. If blocks with that name are already in the folder, the new ones are called `Title [id] (2) 001.mp4`. With **Convert with ffmpeg when it ends**, each finished block is converted on its own. A `|` in a name is fine: ffmpeg's `concat:` splits on it, so such a block is hard-linked (or copied) into the temp folder first.

#### Joining the blocks into one file

With **Also join the blocks into one file when it ends** ticked, `Job._join_blocks` runs once every block is finished, in `_run_live` and, for each recording's blocks, in `convert_leftovers`. It writes a list for ffmpeg's concat demuxer (`write_concat_list`) and copies the blocks into one file:

```
ffmpeg -f concat -safe 0 -i joining.txt -map 0 -c copy -movflags +faststart "Title [id].mp4"
```

- **Each block gets a `duration` line**, the time from its first picture to the end of its last (`video_span`, from ffprobe's packet times). Left to itself, the concat demuxer starts each file where the one before ends, and an MP4 block ends with its sound, which runs up to one AAC frame past the last picture. That put a gap of about 11 ms into the sound at every join, and the gaps add up. With the picture lengths, the joined file has every picture and AAC frame of the stream at the same time as in the stream itself, to the microsecond. Checked on a 40-second test stream in 10 blocks, MP4 and `.ts`, and on a real Twitch recording in 4 blocks of 2 minutes with an ad break left out.
- **Named after the first block without its number** (`joined_name`): `Title [id] 001.mp4` gives `Title [id].mp4`, and `Title [id] 001 [1080p50].mp4` gives `Title [id] [1080p50].mp4`. `.ts` blocks join into an MP4, so `find_leftovers` never takes the joined file for an unfinished recording. If MP4 can't hold the streams, it's tried again as MKV.
- **Joined before converting.** Blocks that were each re-encoded don't join exactly: each 1080p50 block's AAC starts with the encoder's priming frame, which the MP4 edit list hides, but the concat demuxer copies it in, so every join got an extra 21 ms of sound. So the copied blocks are joined first, and the joined file then goes through `_convert_recording` with the blocks.
- One block, blocks of different kinds (one kept as `.ts` among MP4s), and ffmpeg errors leave the blocks as they are and log why. Cancel deletes the half-joined file and keeps the blocks.

`tests/test_live.py` checks the joined file against the stream picture by picture and frame by frame, for MP4 and `.ts` blocks, for an MP3 conversion (no gaps between MP3 frames), and for Convert leftover recordings.

#### Convert leftover recordings

The button runs `Job.convert_leftovers`. `find_leftovers` looks in the Save to folder itself, not the folders inside it, for:

- unfinished blocks, `Title [id] NNN.part.ts`, grouped by name,
- `.ts` files and yt-dlp's `.part` files that ffprobe says are MPEG-TS.

The window lists them and asks first, because each recording is deleted once its converted copy is saved. Unfinished blocks are finished into MP4s as above. Then every file is converted the way **Convert with ffmpeg when it ends** would. If that's unticked, each one is copied into an MP4 (`-c copy`). The button is grey while a download or recording runs, so it never touches a file that's still being written.

#### Twitch ads: the "Ad Removed" screen

Twitch puts its ads into the stream, made by a different encoder from the streamer's. They can reach yt-dlp's ffmpeg without their own SPS and PPS (the settings an H.264 picture is read with). For live HLS yt-dlp always downloads with ffmpeg, and ffmpeg's MPEG-TS muxer puts the stream's own SPS and PPS in front of every keyframe that lacks them (`mpegtsenc.c`: "SPS and PPS are assumed to be available in 'extradata' if not found in-band"). Read with the wrong settings, every ad picture decodes as coloured blocks, and ffmpeg writes lines like `[NULL @ 0x…] illegal memory management control operation 32` and `reference count 3 overflow` for each one. ClipClaw passes `-loglevel error`, but these are errors, so they still come through. The pictures can't be repaired, because their real settings are gone. In one real 10-minute block, 3:01 of ad (from 6:28) was broken and the other 7 minutes decoded with no errors.

`tsclean.py` finds them and puts a black "Ad Removed" screen in their place. `TsCleaner` takes MPEG-TS bytes with `feed()` and gives them back with the bad pictures replaced:

1. It reads the PAT and PMT to find the H.264 stream (stream type `0x1B`) and puts each picture's PES together from its TS packets. Any other stream, and anything it can't make sense of, passes through as it came.
2. It reads every SPS and PPS, and the first slice header of every picture, the way a decoder would (Exp-Golomb numbers, with the emulation prevention bytes taken out). Read with the wrong settings, some field comes out impossible: a keyframe whose `frame_num` isn't 0, a QP above 51, `disable_deblocking_filter_idc` above 2, more reference pictures than H.264 allows, prediction weights out of range, or a `frame_num` that doesn't follow on from the last reference picture's.
3. It holds each picture group (a keyframe and the pictures up to the next one, or 10 seconds at most) until the group is complete. The group fails if its keyframe fails, or if at least a quarter of its pictures do.
4. A failed group is replaced only if its SPS has already passed in an earlier group. That's always true of a Twitch ad, since the muxer gave it the stream's own SPS. A stream the reader gets wrong is saved as it comes rather than covered, and so is an ad at the very start, before the stream's own pictures.
5. The sound is held until the pictures past it are decided. Sound that plays during the ad goes too.
6. Nothing of the ad break is given back until the next good group arrives, because the screen says when that is. Then `_fill` writes the screen from the end of the stream's last picture to the start of that group: a keyframe every 2 seconds and repeats of it at the stream's own frame rate, with silent AAC frames from the end of the stream's last sound to the start of its next. The times of the stream itself aren't touched. Only the start and end are kept while it waits, so a long ad takes no memory. After 15 minutes (`MAX_WAIT`) the screen is written without a time, in case it isn't an ad and nothing after it can be read either.
7. The continuity counters are rewritten for the packets that changed.

**The pictures** come from `adcard.py`, which is a very small H.264 encoder. The recording is never re-encoded, and an MP4 holds one SPS and PPS for the whole file, so pictures from x264, with settings of their own, would stop many players and editors. `AdCard` writes slices that go with the stream's own SPS and PPS instead:

- In a keyframe, each macroblock with the edge of a letter in it is stored as samples (`I_PCM`). Every other one is Intra 16x16, predicted from the block above or to the left, with no residual. A 1080p keyframe is about 260 KB.
- The pictures after it are P slices where every macroblock is skipped, 20 to 80 bytes each.
- The PPS says whether the stream uses CAVLC or CABAC, so both are there. The slice data is made once per ad break, and each picture only gets a new header.
- `can_write` says no to 10-bit, 4:2:2, 4:4:4, MBAFF, `pic_order_cnt_type` 1 and slice groups. Then the ad break is cut out as it was before: everything after it has its PTS, DTS and PCR moved back by the time left out (modulo 2^33), and the log says "Left out 3:01 of pictures that can't be shown, 6:28 into the recording."

The silent AAC frame is built from the ADTS header of the stream's last frame, for AAC-LC from mono to 7.1. Other sound just has a gap.

**The letters** are in `assets/ad-removed.png` (Inter SemiBold), side by side, with their places in a PNG text chunk. `adcard.py` reads the PNG itself, since ClipClaw doesn't need Pillow. To change the words, add any new letters to `LETTERS` and run `python scripts/make_ad_removed.py path/to/Inter-SemiBold.otf`.

**The times** are the ones a player shows, in whole seconds rounded down, so jumping there lands just before the stream resumes. For blocks, `_next_block` works out where ffmpeg's segment muxer will cut: at the first keyframe at or past each multiple of the block length, counted from when the first stream (picture or sound) starts. The screen's own keyframes count too, so a block can start in the middle of an ad. `TsCleaner` gets the block length from `_BlockSaver`, or from `_run_live` for a **From the start** recording that's cut up afterwards.

The log says "Put an "Ad Removed" screen over pictures that can't be shown, from 6:28 to 9:29 in the recording. On Twitch that's an ad break." `_BlockSaver` sends the bytes through a `TsCleaner` on their way to the segment muxer, so the blocks still join exactly. A whole recording (no blocks, or **From the start**) and each whole `.ts` that **Convert leftover recordings** finds go through `clean_file()` in `Job._clean_recording`. That writes a cleaned copy in the temp folder and only replaces the recording if there was something to cover. `_record` drops ffmpeg's `[NULL @ …]`, `[h264 @ …]` and `[hevc @ …]` lines and their "Last message repeated" lines (`_PictureNoise`), and logs one plain line in their place.

`tests/test_tsclean.py` builds the bug: 4 s of stream, a 3 s ad from another x264 preset with its SPS and PPS stripped (`filter_units=remove_types=7|8`), and 4 s more, joined with the concat demuxer into MPEG-TS so the muxer puts the stream's SPS in front of the ad's keyframes. The cleaned file decodes with no errors, keeps every picture of the stream at its own time, and is dark and silent in between. It's checked fed in 1000-byte pieces too. The block and time on the screen are checked against blocks ffmpeg really cut. `tests/test_adcard.py` decodes the screen for nine kinds of x264 stream and compares every pixel. Cisco's OpenH264 decoder gave the same pixels as ffmpeg's for four of them (checked by hand, not in the tests). On a real 10-minute 1080p60 Twitch block with 3:01 of broken ad, the cleaned file ends at the same time as the original for picture and sound, the sound has no gap, and the stream resumes at 9:29 as the screen says. On 13 streams from x264 with other settings (baseline, CAVLC, interlaced, 10-bit, 4:4:4, slices, open GOP, intra refresh, weighted prediction, B-pyramid), every picture passed and nothing was replaced.

On Twitch, paste the channel link. When the channel is offline, yt-dlp reports "The channel is not currently live" and `--wait-for-video` retries every 30 seconds. `--live-from-start` on Twitch downloads the broadcast's VOD while it's still being written, so it only works when the streamer saves past broadcasts. Otherwise yt-dlp warns and records from now. Other sites ignore `--live-from-start`.

### Other downloaders: gallery-dl, you-get and Instaloader

`router.py` picks a chain of tools for each link: the first one gets the link, and the next one takes over if it fails. `Job.run` in `downloader.py` walks the chain. The links box shows the first two names of each chain beside each link (`router.label`), for example `yt-dlp/gallery-dl`.

| Links | Chain | Passed on when |
| --- | --- | --- |
| Pixiv (`router.GALLERY_ONLY`) | gallery-dl | nothing to pass on to: yt-dlp has no Pixiv extractor |
| DeviantArt, ArtStation, Danbooru, Gelbooru, Safebooru, e621, Wallhaven, Behance, imgbox; Imgur albums, Reddit galleries, direct `i.imgur.com` and `i.redd.it` pictures | gallery-dl, yt-dlp | any failure |
| X (Twitter), Reddit, Tumblr, Flickr, Imgur, Pinterest, Bluesky | yt-dlp, gallery-dl | any failure, such as "No video could be found in this tweet" |
| Instagram profiles, `/p/` posts, stories | Instaloader, yt-dlp | any failure |
| Instagram `/reel/` and `/tv/` | yt-dlp, Instaloader | any failure |
| Youku, iQiyi, Mango TV, Tencent Video (`v.qq.com`), Sohu TV, LeTV | you-get, yt-dlp | any failure |
| Bilibili, AcFun, Douyin, Ixigua, Weibo, Kuaishou | yt-dlp, you-get | any failure |
| Anything else | yt-dlp, gallery-dl | only yt-dlp's "Unsupported URL" |

Before the chain runs, `Job.run` and `Job.expand` pass the link through `router.tidy_url`, and the log shows the result when it changes (`Tidied the link to ...`). **Find this video's languages** does the same. For Bilibili links it removes a language segment in front of the path (`/en/video/...` becomes `/video/...`; also `/xx-yy/`, before `video`, `bangumi`, `festival`, `list`, `medialist`, `audio` and `cheese`) and the tracking keys in `router.TRACKING_KEYS` (`trackid`, `spm_id_from`, `vd_source`, `share_*` and others) plus any `utm_*`. `p`, `t`, `bvid`, `fid` and other keys stay. yt-dlp's `BiliBiliIE` doesn't match the `/en/` form, so without this the link fell through to the generic extractor, which picked the web page itself as "format 0" and stopped at "The extracted extension ('html') is unusual". Every other site's links pass through unchanged apart from surrounding spaces.

A tool that isn't installed is left out of the chain, and Live stream always uses yt-dlp alone. A Pixiv link whose chain has no gallery-dl left (the tick box off, or gallery-dl missing) fails in `Job.chain` with `pixiv.NEEDS_GALLERY_DL` rather than going to yt-dlp, and so does `Job.expand`. When every tool fails, the error names each one. With **Download whole playlists and channels**, a link whose chain starts with another tool isn't split by yt-dlp first, and one that yt-dlp can't list goes to the next tool whole.

How each one runs (`build_other_args`):

| Tool | Arguments | Files |
| --- | --- | --- |
| gallery-dl | `--config-ignore --no-colors -o output.mode=pipe -d <folder>`, plus `-c <pixiv-login.json>` for a Pixiv link once you've signed in, `--cookies-from-browser`, and with Audio only `--filter "extension not in (...pictures...)"` | The paths it prints, one per line. `# path` is a file it already had. Exit code 64 means it has no extractor for the link. |
| Instaloader | `--dirname-pattern <folder>/Instagram/{profile} --filename-pattern {date_utc}_UTC_{shortcode} --no-metadata-json --no-captions --no-video-thumbnails --no-profile-pic`, plus `--load-cookies`, `--stories-only` for a stories link and `--no-pictures` with Audio only. The target is `-<shortcode>` for a post and the account name for a profile. | New or changed files under `<folder>/Instagram` |
| you-get | `--no-caption -o <folder>`, plus `--playlist` with playlists on | New files in `<folder>` |

Without conversion or Audio only, `<folder>` is the Save to folder itself, so each tool skips the files it already saved there. Otherwise it's the temp folder: every video is converted (`Job._convert`) or has its sound saved (`build_audio_command`) into the same folders inside Save to, and pictures are moved there as they are, or left out with Audio only. If the tool fails partway, the files it finished are still converted and moved. Audio language, Burn in subtitles and Only part of the video don't apply, and the log says so.

They run with the Python ClipClaw runs on (`python.exe` rather than `pythonw.exe` on Windows), from their own folder, through `extras.LAUNCHER`: `python -s -W ignore::RuntimeWarning:runpy -c <launcher> <pylib> <module> <args>`. The launcher adds `pylib` with `site.addsitedir`, so `.pth` files there work, and runs the module with `runpy`. For you-get it also puts an empty module in `sys.modules["dukpy"]` first. you-get imports all of its site modules on start, and its YouTube module calls `exit(0)` when dukpy is missing. ClipClaw installs you-get with `--no-deps` (dukpy is a compiled JavaScript engine for YouTube alone, and YouTube never goes to you-get), so without the stand-in you-get quit silently with exit code 0 on every link, and ClipClaw reported "you-get finished but saved nothing". you-get's colour codes are left out of the log.

`tests/test_bilibili.py` checks `tidy_url`, that yt-dlp's Bilibili extractor takes the tidied link, the certificate retry below, and that the launcher gets you-get past the missing dukpy.

`tests/test_other_downloaders.py` checks the chains, the arguments, the install and update steps, and runs stand-in tools to check the hand-over between tools, the files that are found, the folders they end up in and Audio only.

### Pixiv sign-in

gallery-dl reads Pixiv through the phone app's API (`PixivAppAPI`), which needs an OAuth refresh token. Without one it stops with `AuthenticationError: 'refresh-token' required. Run gallery-dl oauth:pixiv to get one.` `pixiv.py` does what `gallery-dl oauth:pixiv` does, behind **Sign in to Pixiv** in the advanced options:

1. `pixiv.login_url` makes a PKCE verifier (`secrets.token_urlsafe(32)`) and opens `https://app-api.pixiv.net/web/v1/login?code_challenge=<S256 of it>&code_challenge_method=S256&client=pixiv-android` in the browser.
2. After the user signs in, Pixiv redirects to `.../web/v1/users/auth/pixiv/callback?state=...&code=...`, which redirects to `pixiv://account/login?code=...&via=login`. The code lasts about 30 seconds.
3. `pixiv.exchange` posts the code and verifier to `https://oauth.secure.pixiv.net/auth/token` (`grant_type=authorization_code`) with the Android app's public client id and secret, the same ones gallery-dl uses, and gets back `refresh_token` and `user`.
4. `pixiv.save` writes `pixiv-login.json` in the settings folder (`paths.config_dir()`, mode 0600) as a gallery-dl config file: `{"extractor": {"pixiv": {"refresh-token": ...}}, "clipclaw": {"pixiv-name": ...}}`. `build_other_args` passes it with `-c` for Pixiv links only. gallery-dl loads `-c` files even with `--config-ignore`. The token never goes on a command line or into the log.

How the code gets from the browser to ClipClaw:

- **Windows:** while the sign-in window is open, `pixiv.register_handler` makes ClipClaw the handler for `pixiv:` links under `HKEY_CURRENT_USER\Software\Classes\pixiv`, with the command `"<pythonw.exe>" -I -m clipclaw --pixiv-callback "%1"`. `-I` keeps the browser's current folder off `sys.path`. `gui.main` sees `--pixiv-callback` before it builds a window, and `pixiv.handle_callback` writes the link to `pixiv-callback.txt` in the settings folder and exits. The open window checks for that file every half second (`pixiv.take_callback`, which reads it once and deletes it). `pixiv.unregister_handler` removes the key when the sign-in window or ClipClaw closes. If `pixiv:` already belongs to another program, ClipClaw doesn't touch it, and the window shows only the copy-by-hand steps.
- **Everywhere:** the copy-by-hand steps. The user copies the `callback?state=` address from the browser's developer tools. While a sign-in page is open, the window watches the clipboard every half second and takes anything with `code=` in it that wasn't there when the window opened. The address can also be pasted into the box and sent with **Finish**. `pixiv.parse_code` takes a bare code, the `pixiv://` link or the callback address.

`pixiv.exchange` turns an `invalid_grant` or HTTP 400 into "Pixiv didn't accept the code. Codes only work for about 30 seconds...". The exchange runs on a worker thread and reports back through the `("call", fn, *args)` event.

When gallery-dl still fails, `Job._fetch_other` replaces its last error line with `pixiv.SIGN_IN_HELP` for `'refresh-token' required` and `pixiv.EXPIRED_HELP` for `Invalid refresh token`, and leaves gallery-dl's "Run `gallery-dl oauth:pixiv`" line out of the log. `friendly.py` turns the `[pixiv][warning] No 'PHPSESSID' cookie set` warning into a hint about **Use cookies from**: gallery-dl fills in works the app API hides (`limit_sanity_level`) from the website's own API, which only lists R-18 works for a signed-in browser.

`tests/test_pixiv.py` checks the routing, the error messages, that the token only goes to gallery-dl for Pixiv links and never on the command line, the PKCE link, code parsing, the token exchange against a stand-in, the registry handler against a stand-in `winreg`, and the sign-in window end to end. The real exchange with Pixiv can't run in CI.

### Reddit without signing in

In 2026 Reddit stopped serving a post's JSON (`reddit.com/<post>/.json`) to visitors who aren't signed in. yt-dlp's `RedditIE` then ends with "Account authentication is required" ([yt-dlp issue 17856](https://github.com/yt-dlp/yt-dlp/issues/17856)) and gallery-dl with "You've been blocked by network security".

The bundled yt-dlp plugin `clipclaw_reddit.py` works around that:

- `ClipClawRedditIE` overrides `RedditIE` (`plugin_name="clipclaw"`, so yt-dlp tags its lines `[Reddit+clipclaw]`). yt-dlp's own extractor always goes first. Only when it fails with one of the messages in `_REFUSED` does the plugin fetch the post's embed page (`embed.reddit.com/<post>/?embed=true`, which Reddit makes for other websites), then its ordinary page, with yt-dlp's Firefox impersonation. Private and quarantined posts give other messages and stay closed. It doesn't answer CAPTCHAs or Reddit's JavaScript check (`js_challenge`): if neither page holds the post, `what_came` logs what Reddit sent and yt-dlp's own error stands.
- `read_embed` takes any `v.redd.it` video, `packaged-media-json` MP4s or `i.redd.it` pictures in the embed page, which holds only the one post. `packaged_formats` reads those MP4s, which come with sound.
- `read_page` reads the ordinary page. It finds the `<shreddit-post>` whose `id` is `t3_<post id>` and looks only inside it, so videos in comments and promoted posts don't count. It takes the video from `<shreddit-player src>` (a signed HLS link on `v.redd.it`), or else from the post's `content-href`. A link to another site goes on to yt-dlp's extractor for that site.
- `video_formats` reads both the HLS playlist and `DASHPlaylist.mpd`. Reddit refuses the unsigned HLS playlist for some videos and still serves the DASH one.
- `ClipClawVRedditIE` takes `v.redd.it/<id>` links, which otherwise redirect to the post and hit the sign-in.
- For a post with only pictures, the plugin fails with `PICTURES` and the full-size `i.redd.it` links. `router.reddit_pictures` reads them from the error, and `build_other_args` gives them to gallery-dl in place of the post, with `extractor.directlink.directory` and `.filename` set so they land in `reddit/<subreddit>/<post id> <name>`.

`signin.explain` turns sign-in and cookie failures into what to do next, for every site: a cookie file that's locked or encrypted (Chrome and Edge on Windows), a browser with no cookies on this computer, and Reddit refusing a visitor. `Job.run`, `Job.expand` and `find_languages` use it for the final error. The tools' own lines stay in the log above it. When a browser's cookies can't be read, yt-dlp stops before it asks the site, so for Reddit links `Job.run` runs it once more without cookies.

`tests/test_reddit.py` checks the page reader against stand-in pages, when it's used and when it isn't, the hand-over of pictures and the messages. CI can't count on reaching Reddit, so nothing there downloads from it.

### Certificate errors

yt-dlp checks HTTPS certificates against its bundled `certifi` list, not the system's. Antivirus HTTPS scanning (Avast, AVG, Kaspersky, ESET, Bitdefender) and many company or school proxies re-sign every site with a root certificate they add to the Windows store only, so yt-dlp fails with `[SSL: CERTIFICATE_VERIFY_FAILED] ... self-signed certificate in certificate chain`. ClipClaw's own update checks and the Python tools (you-get and the rest) use Python's default context, which reads the Windows store, so they aren't affected.

When a yt-dlp run fails with `CERTIFICATE_VERIFY_FAILED` (`downloader.CERT_ERROR`), `Job._system_certs_retry` sets a process-wide flag, logs `CERT_RETRY` and runs the same step again. With the flag set, `_common_ytdlp_args` adds `--compat-options no-certifi`, which makes yt-dlp load the system store instead (see "Differences in default behavior" in yt-dlp's README). The flag stays on until ClipClaw closes, so later links skip the failed first try. A second certificate error logs `CERT_HELP`, which names the usual causes, and the link fails as usual. The retry covers downloads (`_download_once`), live recordings (`_record`), playlist reading (`_expand`) and `find_languages`. ClipClaw never turns certificate checks off (`--no-check-certificates`).

### Playlists and channels

With **Download whole playlists and channels** on, ClipClaw first asks yt-dlp for the list of videos, then downloads them one by one. The status line shows `[3/12]` and each video can fail, be cancelled or be retried on its own. This adds a few seconds per link, because every link is read twice, so leave it off when you're only downloading single videos.

### Cookies

Some videos only play when you're signed in: age-restricted YouTube videos, members-only videos, and paywalled News Corp videos. Sign in to the site in your browser, tick **Use cookies from** and pick that browser, and yt-dlp reads your cookies from it. While the box is unticked, no cookies are used.

- Firefox works best on every system.
- gallery-dl and Instaloader read the same browser. you-get doesn't take cookies.
- On Windows, Chrome, Edge and other Chromium browsers lock and encrypt their cookies in a way yt-dlp often can't read. ClipClaw spots that and says to use Firefox for that site instead (`signin.explain`).
- yt-dlp reads the cookies on your own computer and sends them only to the video site. ClipClaw never stores or sends them anywhere.

### Faster conversion with the graphics card

When **Use the graphics card when it can** is on, the first conversion of a session checks which hardware encoders the bundled ffmpeg has and tries a one-second test encode with each:

- Windows: NVIDIA (NVENC), then Intel Quick Sync, then AMD (AMF)
- Linux: NVIDIA (NVENC), then Intel Quick Sync
- macOS: VideoToolbox

It uses the first one that works, for conversions and for cutting clips, and says which in the log. If none works, or a conversion or cut with the graphics card fails partway (some drivers refuse certain videos), ClipClaw converts with x264 on the CPU instead and keeps using x264 until you restart the app. Graphics card encoders need slightly bigger files than x264 for the same picture quality. Turn the option off if you want the smallest files.

### Extra sites

ClipClaw works with every site yt-dlp supports. It also bundles two yt-dlp plugins: one that gets Reddit posts without signing in (see [Reddit without signing in](#reddit-without-signing-in)), and one for News Corp Australia sites, such as NT News, news.com.au, the Herald Sun and The Daily Telegraph. Their video pages build the player with JavaScript, so yt-dlp can't find the video on its own. Paywalled videos still need a subscription. The user guide ends with a list of every site ClipClaw can download from, sorted by media type (see [The user guide](#the-user-guide)).

A note on 50 fps: sources at 25 or 50 fps convert cleanly. A 30 or 60 fps source has frames duplicated or dropped to reach 50, which can look slightly uneven on smooth pans.

## Where the tools come from

Every tool is downloaded from its official release channel over HTTPS and checked against its published SHA-256 checksum. A download without a published checksum isn't installed. Every redirect has to stay on HTTPS. For yt-dlp, ClipClaw also checks the checksum file's OpenPGP signature against yt-dlp's signing key (fingerprint `AC0C BBE6 848D 6A87 3464 AF4E 57CF 6593 3B5A 7581`), which is built into ClipClaw. If yt-dlp ever changes that key, yt-dlp updates stop with a message until a new ClipClaw ships the new key. The copy you already have keeps working.

| Tool | Windows and Linux | macOS |
| --- | --- | --- |
| yt-dlp | [yt-dlp releases](https://github.com/yt-dlp/yt-dlp/releases) | same |
| deno | [deno releases](https://github.com/denoland/deno/releases) | same |
| ffmpeg, ffprobe | [yt-dlp/FFmpeg-Builds](https://github.com/yt-dlp/FFmpeg-Builds) | [Martin Riedl's build server](https://ffmpeg.martin-riedl.de) |
| gallery-dl | [PyPI](https://pypi.org/project/gallery-dl/) | same |
| you-get | [PyPI](https://pypi.org/project/you-get/) | same |
| Instaloader | [PyPI](https://pypi.org/project/instaloader/) | same |

deno is there because yt-dlp now needs a JavaScript runtime to download from YouTube.

gallery-dl, you-get and Instaloader are Python programs published only on PyPI for every system, so `extras.py` installs them with pip, from PyPI only:

```
python -s -m pip install --isolated --index-url https://pypi.org/simple --disable-pip-version-check --no-input --no-warn-script-location --only-binary :all: --target pylib.new -- gallery-dl instaloader
python -s -m pip install ... --no-deps -- you-get
python -s -m pip install ... -- browser-cookie3
```

- pip checks each file against the SHA-256 that PyPI's index gives for it.
- `--isolated` ignores pip config files and `PIP_*` settings, so nothing can point it at another index. `--only-binary :all:` installs only wheels, so no build script runs.
- you-get goes in with `--no-deps`: its one dependency, dukpy, is a compiled JavaScript engine for its YouTube extractor, and ClipClaw never sends YouTube to you-get.
- `browser-cookie3` lets Instaloader's `--load-cookies` read a browser. If it won't install, the log says so and the rest still goes in.
- Everything goes into `pylib.new`, which replaces `pylib` only once pip has finished. A failed update leaves the old copy working.
- On each check, ClipClaw asks PyPI's JSON API for the newest version of each one and compares it with the `.dist-info` folders in `pylib`. pip only runs when one is missing or out of date.
- The Python ClipClaw runs on may have no pip. pipx 1.21 builds its environments with uv when uv is installed (or `PIPX_DEFAULT_BACKEND=uv`), and uv seeds no pip; some Linux system Pythons ship without it too. `pip_runner` then picks, in order:
  1. `python -s -m pip`, when `python -m pip --version` works.
  2. The wheel ensurepip installs pip from: `ensurepip/_bundled/pip-*-py3-none-any.whl` in the standard library, or `/usr/share/python-wheels` where a Linux distribution moved it.
  3. The newest `py3-none-any` pip wheel listed in `https://pypi.org/pypi/pip/json`, downloaded over HTTPS, checked against the `sha256` digest listed there, and kept in `pip/` next to `pylib`. A download that doesn't match is deleted. The next check reuses the wheel while its hash still matches PyPI's.

  pip runs straight from the wheel, as `python -s <dir>/pip-X-py3-none-any.whl/pip install ...` with the same arguments as above. Nothing is installed into ClipClaw's own environment. If all three fail, the error starts with "pip isn't installed for the Python ClipClaw runs on" and says why, the three show as missing (or keep the copy already in `pylib`), and yt-dlp gets every link.

They're installed in your user folder, not system-wide:

- Windows: `%LOCALAPPDATA%\clipclaw\bin`
- macOS: `~/Library/Application Support/clipclaw/bin`
- Linux: `~/.local/share/clipclaw/bin`

gallery-dl, you-get and Instaloader go in `pylib` next to `bin`. A pip wheel ClipClaw downloads goes in `pip` next to them.

If you're offline when the app opens, it keeps using the copies it already has. On platforms with no official build (for example 32-bit ARM Linux), it uses whatever is on your `PATH`.

## Reporting bugs and requesting features

Press **Bugs / feature requests** at the bottom of the window, pick Bug or Feature request, type your message and press Send. ClipClaw adds your username (the Windows username on Windows), its version, your operating system and your Python version. You can also add your name, which is optional. "Include the log of this session" is ticked by default and adds the newest lines of the log box (video links and file names, with your home folder shown as ~), trimmed to fit. Reports go to a public ntfy.sh topic. Only the report's title and the name you typed can be read there. Your message, the log, your username and the system details are encrypted, and only the developer can read them.

### Reading encrypted reports (developer)

Reports are locked with a public key built into ClipClaw (`BUILTIN_PUBLIC_KEY` in `src/clipclaw/feedback.py`). The matching private key stays on your own computer.

One-time setup:

1. Run `clipclaw-keys new`. It saves your private key to `~/clipclaw-reports.key` and prints the public key and its key ID.
2. Back up the key file, for example in your password manager. If you lose it, reports locked with its public key can never be read. Never commit it or share it.
3. Paste the public key into `BUILTIN_PUBLIC_KEY` and release a new version. The public key is safe to publish.

To read reports:

- `clipclaw-decrypt` fetches the topic (ntfy keeps messages for about 12 hours) and prints each report decrypted.
- `clipclaw-decrypt --paste` decrypts a report you copied from the ntfy app or web page.
- `clipclaw-decrypt saved.txt` decrypts every report in a text file.
- `clipclaw-decrypt --json PATH` decrypts an archive of the topic saved as JSON Lines (see below).
- Use `--key FILE` (repeatable) or `CLIPCLAW_REPORT_KEY` for a key in another place. If you ever make a new key, keep the old file and pass both, because each report names the key ID it needs.

`clipclaw-keys show` prints the public key for your key file if you need it again.

#### Decrypting an archive

ntfy only keeps reports for about 12 hours. If you keep a copy of the topic with a logger that writes JSON Lines, `--json` reads it:

```
clipclaw-decrypt --json path/to/archive
clipclaw-decrypt --json path/to/archive/messages-2026-12.jsonl
```

`PATH` can be a folder, in which case every `messages-*.jsonl` file in it is read, oldest first, or a single `.jsonl` file. Each line has to be a JSON object with the ntfy message, exactly as ntfy sent it, under `"ntfy"`. Each report is printed with its send time in your computer's time zone, and a message saved twice (same ntfy ID) is shown once.

ntfy turns a message over 4 KB into an attachment. If a line has `"attachment_file"`, that file is read instead of the message text. Its path is relative to the folder holding the `.jsonl` file, and a path that leads out of that folder is refused. A line with `"attachment_error"` is shown with that error.

## Updating the app itself

ClipClaw checks PyPI for a newer version of itself when it opens, and again when you press **Check for updates**. Both run in the same order: ClipClaw first, then the tools. If a newer ClipClaw is out, the tool check waits until the user picks **Update** or **Stay on**, so a restart never cuts a tool download short. Closing the offer counts as Stay. If the update fails, or the user doesn't restart, the tool check runs then. `check_all_updates` in `gui.py` holds the order, and `tests/test_update_order.py` checks it. The first line of the Tools box (under **Show tools and versions**) shows your version and whether a newer one is out. If there is one, you can choose **Update** or stay on your current version. On Windows, Update closes ClipClaw and runs the installer in a new window. That run only reinstalls ClipClaw with pipx: it skips the Python, pipx, PATH, tools and shortcut steps, because those are already set up and ClipClaw checks the tools itself when it opens. If it can't find pipx, it runs the full install instead. On macOS and Linux, it upgrades with pip and restarts the app. If you're offline, it skips the check without a message.

You can also update by hand. On Windows, run `install-clipclaw.bat` again. `pipx upgrade clipclaw` doesn't work for a copy the installer set up, because the installer pins the exact release file it downloaded. On macOS and Linux, if you installed with `pipx install clipclaw`, run `pipx upgrade clipclaw`.

#### How the installer picks the version

pip's simple index (`pypi.org/simple/clipclaw/`) is served through a CDN cache and can be several minutes behind a new release. PyPI's JSON API (`pypi.org/pypi/clipclaw/json`) is what the app's own update check reads. So step 3 of `install-clipclaw.bat` doesn't ask pip for "clipclaw". It runs the Python at the end of the batch file (after the line `rem CC_LOOKUP_PY`), which prints the newest version and its wheel's URL on files.pythonhosted.org, then installs that file with `pipx install --force "clipclaw @ <url>" --pip-args=--no-cache-dir`. pip only uses the index for ClipClaw's dependencies, and the cache is off so it can't reuse an older download.

- **Which release.** The newest final release with a wheel that isn't yanked, read from `releases`. Pre-releases are skipped. If PyPI ever drops `releases` from the JSON, it uses `info.version` and `urls`. `pick_latest` in `selfupdate.py` follows the same rules, and `tests/test_installer_lookup.py` checks the two agree.
- **The Update button.** The app passes the release its update window showed in `CLIPCLAW_OFFERED_VERSION` and `CLIPCLAW_OFFERED_WHEEL`, and the installer installs that without asking PyPI again. Two separate lookups a few seconds apart could otherwise land on CDN cache nodes with different answers. The installer only accepts a wheel on files.pythonhosted.org whose file name matches the version.
- **PyPI's JSON can't be reached.** The lookup tries three times, 5 seconds apart, with a 20 second timeout each, then prints nothing. The installer falls back to `pipx install --force clipclaw --pip-args=--no-cache-dir`.
- **The wheel download fails.** The installer waits 10 seconds and tries once more, then falls back to the plain install above.
- **The fallback gave an older version.** After installing, the installer compares the installed version with the one PyPI listed. If they differ, it says the index is a few minutes behind and to run it again in 10 minutes.
- **Overrides.** `CLIPCLAW_PACKAGE` skips the lookup and installs exactly what it names (CI uses the checkout). The installer prints "CLIPCLAW_PACKAGE is set, so installing exactly: ..." when it does this. `CLIPCLAW_TEST_PYPI_JSON` points the lookup at another URL, and CI sets it to an address that refuses connections to test the fallback.
- **Keeping installer settings out of the app.** ClipClaw started with "Start ClipClaw now" inherits the installer window's environment. Installers before 0.2.12 set `CLIPCLAW_PACKAGE` to the wheel they had just installed, so an app started that way passed it to its next Update, and the installer silently reinstalled the same version. Two guards stop this now. The installer clears `CLIPCLAW_PACKAGE`, `CLIPCLAW_UPDATE`, `CLIPCLAW_PY`, `CLIPCLAW_OFFERED_*`, `CLIPCLAW_TEST_*` and `CLIPCLAW_DEBUG` just before it starts ClipClaw. `launch_windows_installer` in `selfupdate.py` also drops everything in `INSTALLER_ONLY_VARS` (`CLIPCLAW_PACKAGE`, `CLIPCLAW_TEST_PYPI_JSON`, `CLIPCLAW_TEST_NO_PYTHON`, `CLIPCLAW_NONINTERACTIVE`, `CLIPCLAW_DESKTOP_SHORTCUT`) from the environment it hands the installer. A copy that is already stuck gets free by opening ClipClaw from the Start menu once and pressing Update. The Windows installer CI job runs the update path with the PyPI lookup (no `CLIPCLAW_PACKAGE`) and checks it installs the offered release.

## Development

```
pip install -e ".[test]"
pytest
python tests/smoke.py   # downloads the real tools and converts a test clip
```

`pytest` doesn't go online. Every test that builds the window would otherwise run ClipClaw's real start-up checks: ask PyPI for a newer ClipClaw, then download the tools. `tests/conftest.py` answers the PyPI check with the version under test and turns the tool check into a no-op for every test. A test that needs another answer patches `selfupdate.fetch_latest`, `selfupdate.status` or `tools.update_all` itself, as `tests/test_update_order.py` does. Keep it that way: `__version__` in the repo is usually behind the newest release on PyPI, so a real check finds a "newer" ClipClaw and opens the update offer in the middle of a test. On the macOS Intel runner that offer left `root.update()` waiting forever. The tests in `tests/test_update_order.py` open the offer on purpose, so their `pump` handles one event at a time (`dooneevent`) and can always stop when its time is up. Don't call `root.update()` while the offer is open.

If a single test runs for 2 minutes, pytest prints every thread's stack (`faulthandler_timeout` in `pyproject.toml`), so a hang shows where it is.

### The user guide

The guide in [docs/guide](docs/guide) ships inside the package and opens from the **Guide** button. When you add, rename or remove an option, update the guide in the same pull request. `tests/test_guide.py` fails if a button, tick box or choice in the window isn't named in the guide, or if a picture it points to is missing.

To retake every screenshot after a layout change (Linux, needs Xvfb and Pillow):

```
pip install pillow
python scripts/screenshots.py
```

The script fills the window with example data, so it doesn't go online. `ad-removed.png` isn't a picture of the window: the script draws it with `adcard.py`, the way a recording gets it. The **Screenshots** workflow runs it on every push to `main` that touches the app or the guide, and opens a pull request when the pictures change.

The guide ends with **Sites ClipClaw can download from**, about 1,040 sites in 19 categories by media type (video sharing, TV, news, music, podcasts, pictures, comics and so on). Don't edit that section by hand. The sites and their categories live in [scripts/supported_sites.txt](scripts/supported_sites.txt), one site per line, and `scripts/supported_sites.py` writes the section from it:

```
python scripts/supported_sites.py           # rewrite the section in docs/guide/guide.md
pip install yt-dlp
python scripts/supported_sites.py --check   # yt-dlp extractors the list leaves out
```

`--check` prints every working yt-dlp extractor that no line names, so a new yt-dlp release shows what to add. It skips adult sites (any extractor whose tests carry `age_limit: 18`, plus the names in `SKIP`) because the guide leaves them out, and extractors yt-dlp marks as broken. gallery-dl and you-get sites are added by hand from [gallery-dl's list](https://github.com/mikf/gallery-dl/blob/master/docs/supportedsites.md) and the router: only the you-get sites that `router.py` sends to you-get belong in the list. After a refresh, set `LIST_DATE` and `VERSIONS` in the script to what you checked against. `tests/test_guide.py` fails if the guide's section doesn't match the file, if the section isn't the guide's last, or if a site is in two categories.

### Window layout

A section that folds out or away (**Show advanced options**, **Live stream**, **Show tools and versions**) may only make the window taller or shorter. Nothing moves sideways, nothing above the section moves, and the window never gets wider. `tests/test_layout.py` checks this at text sizes 1.333 and 2.0, and fails on the old code.

How the Options box keeps to that, in `App._fit_options` in `gui.py`:

- Advanced options sits in its own frame (`adv_frame`) with its own grid columns, so its 30-character drop-downs can't widen the columns above.
- Its first column and the first column above are set to the same `minsize`, worked out from each side's own widgets whether the section is open or not, so the second columns start in the same place. The third column above isn't matched to the advanced one: it stays as close as its own widgets allow, open or closed.
- An empty frame (`adv_room`) that's never hidden is kept as wide as Advanced options, so the Options box has room for it while it's closed. Column 2 of the Options box takes any spare width, so the first two columns stay as narrow as their widgets.
- The live stream hints and the "On: ..." summary get a `wraplength` from that width, so they wrap instead of widening the window.

Two more things keep the window from widening:

- The tool names beside the links (`route_text`) sit in a read-only Text box of `ROUTE_CHARS` (18) characters, enough for "Instaloader/yt-dlp". The links box is 80 minus 19 characters wide, so together they take no more than the 80 characters the links box used to have. `_show_routes` refreshes it whenever the links, Live stream or the tick box change, and it scrolls with the links box.
- The version and message of each tool in the Tools box wrap to the width the links and Options boxes ask for (`_wrap_tool_labels`), so a long error from pip makes the box taller, never wider. It goes by what those boxes ask for rather than the window's actual width, since the window can be wider than it asks to be (its minimum size) and wrapping to that would make it ask for more.

`tests/test_layout.py` checks both: pasting links of every kind moves nothing, and a long message for every tool leaves the width alone.

On Windows, every widget is a window of its own, and Windows repaints each one the moment it moves. `_resize_around` shows or hides the section, which first lays everything out again inside the old window size, and only then grows or shrinks the window. Painted as it happened, that showed for a moment as widgets squashed into the old size, drawn twice or cut off. Two things stop that:

- **One repaint, inside the click.** On Windows `_resize_around` sends `WM_SETREDRAW` FALSE to the Tk window inside the frame (`winfo_id()`) first, which keeps the old picture on screen while widgets move. Then it does everything in the same call: the change, the new window size (`_settle` applies `wm geometry` and hands Tk's queued ConfigureNotify to the layout with `dooneevent(WINDOW_EVENTS | DONT_WAIT)`), and the layout at that size. `_thaw_redraw` sends `WM_SETREDRAW` TRUE, calls `RedrawWindow` on the frame (`wm frame`) with `RDW_INVALIDATE | RDW_ERASE | RDW_ALLCHILDREN | RDW_UPDATENOW | RDW_FRAME`, handles the Expose events that makes and draws them straight away. Nothing is left for the main loop. A click that arrives while this runs (`self.resizing`) waits for the next idle moment. 0.2.17 thawed on a 40 ms timer instead, and the window took its new size while the old picture still showed.
- **A fast Download button.** The button is drawn from rounded PNGs (`_rounded_png`), one per state. Tk keeps the corners and tiles the middle to the button's size. The middle used to be 2 pixels, so a 209 by 53 button took thousands of tiles, and on Windows each tile of a picture with see-through pixels is blended on its own. Redrawing the button took 150 to 200 ms on a GitHub Windows runner, and it had to redraw whenever the window changed size, by hand too. The middle is now `ROUNDED_MIDDLE` (800 by 200), bigger than the button ever gets, so it takes one tile and the redraw takes about 2 ms. The image element's `width` and `height` keep the button at its old size.

On a GitHub Windows runner, filmed at about 30 frames a second from a separate process, 12 folds showed 54 half-drawn frames before and none after. On macOS and Linux the redraw pause does nothing. `test_window_holds_still_while_a_section_folds` checks that each section freezes the window before anything moves, that it's still frozen when the window changes size, that it repaints exactly once before the click returns, and that nothing moves after that. `test_download_button_picture_is_one_piece` checks that the button is smaller than the picture's middle at both text sizes.

When you add a section that folds out, give it its own frame, reserve its width the same way, wrap any long text to the width that's already there, and add it to `tests/test_layout.py`.

### Releasing

1. Create a GitHub release with a new tag like `v0.1.9`. The tag sets the version on PyPI.
2. The `Publish to PyPI` workflow builds and uploads it using PyPI trusted publishing.
3. Optionally bump `__version__` in `src/clipclaw/__init__.py` to match, so local builds show the right number.

One-time setup: on pypi.org, go to Your account > Publishing and add a pending publisher with project `clipclaw`, your GitHub repo, workflow `publish.yml` and environment `pypi`.

### CI

`.github/workflows/ci.yml` runs the tests on Windows, macOS (Apple Silicon and Intel) and Linux. Each test job stops after 20 minutes. A normal run takes 1 to 3, so anything longer has hung, and the 2-minute stack dump above is in the log. Without the limit GitHub waits 6 hours before it cancels. It also runs these jobs:

- `build` builds the wheel and sdist, runs `twine check` and uploads them as the `dist` artifact.
- `build-download-check` runs after `build` and downloads `dist` the same way the publish workflow does, then checks the file hashes match. Keep the download in its own job. GitHub's artifact list lags behind an upload, so a download in the same job often fails with "Artifact not found" on the first run.
- `site-check` and `ntfy-check` test the NT News extractor and bug report delivery against the live sites.

## License

MIT. The downloaded tools have their own licenses. The ffmpeg builds are GPL.
