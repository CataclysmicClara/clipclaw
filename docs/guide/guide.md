<!--
This guide is bundled with ClipClaw and opens from the Guide button.
When you add or rename an option, describe it here using the exact label
from the window: tests/test_guide.py fails if a label is missing.
To refresh the pictures, run: python scripts/screenshots.py
The last section, Sites ClipClaw can download from, is written by
python scripts/supported_sites.py from scripts/supported_sites.txt.
Edit that file and run the script, not the section itself.
-->

# ClipClaw user guide

ClipClaw downloads videos from YouTube and the other sites yt-dlp supports. For picture galleries, Instagram and a few Chinese video sites it hands the link to gallery-dl, Instaloader or you-get instead, and the links box shows which one each link goes to. You paste links, pick a folder and press Download. The full list of sites is at the end, in [Sites ClipClaw can download from](#sites-clipclaw-can-download-from). This guide explains every button and option. Press **Guide** at the top right of the window to open it inside ClipClaw at any time. It works offline, and the list on the left jumps to any section.

## Downloading step by step

Here's a full download from start to finish, using the default settings.

1. **Copy a video link** from your browser's address bar, for example `https://www.youtube.com/watch?v=...`.
2. **Press Paste** next to the Video links box. ClipClaw adds whatever is on your clipboard on a new line. You can also type or paste straight into the box. Put each link on its own line to download several in one go. The grey name beside each link is the tool that will download it (see [Which tool gets each link](#which-tool-gets-each-link)).
3. **Check the Save to folder.** It starts as your Downloads folder (or your home folder if you don't have one). Press **Browse...** to pick another folder. ClipClaw remembers your choice.
4. **Choose your options.** The defaults give you a 1080p MP4 at 50 frames per second that plays almost anywhere. The next section explains every option.
5. **Press Download.** The status line under the buttons shows what's happening, and the log box below it describes each step in plain words.
6. **When it's done,** the status line says something like "Finished: 1 saved" and the log lists the full path of each saved file. Press **Open** next to the Save to folder to open it in your file manager.

If you press Download with an empty link box, ClipClaw asks you to paste a video link first.

### What the files are called

Each file is named after the video's title, followed by the site's video ID in square brackets. ClipClaw adds a tag for anything it changed, so different versions of the same video never overwrite each other.

| You chose | Example file name |
|---|---|
| No conversion | `My video [abc123].webm` |
| Convert to 1080p50 | `My video [abc123] [1080p50].mp4` |
| Convert and burn in English subtitles | `My video [abc123] [1080p50] [en subs].mp4` |
| Only part of the video, 1:00 to 2:30 | `My video [abc123] [1m00s-2m30s].mp4` |
| Live stream | `My stream 2026-12-16 21_04 [abc123].ts` |
| Live stream, converted when it ends | `My stream 2026-12-16 21_04 [abc123] [1080p50].mp4` |
| Live stream in blocks | `My stream 2026-12-16 21_04 [abc123] 001.mp4`, `... 002.mp4` and so on (`.ts` with Save the blocks as MP4 unticked) |
| Live stream in blocks, joined when it ends | The blocks, plus `My stream 2026-12-16 21_04 [abc123].mp4` |
| A block that isn't finished yet | `My stream 2026-12-16 21_04 [abc123] 003.part.ts` |
| A gallery saved by gallery-dl | A folder for the site and one for the gallery, for example `pixiv/112233445 someone/112233445_p0.jpg` |
| An Instagram post saved by Instaloader | `Instagram/someone/2026-12-16_21-04-00_UTC_C1a2b3c4d5e.jpg` |
| A video saved by you-get | `My video.mp4` |

While a download runs, ClipClaw works in a hidden folder named `.clipclaw-...` inside your Save to folder. It deletes that folder when it's done, or when you cancel or close the app. A live stream is the exception: it's recorded straight into the Save to folder, so you never lose it (see Live stream below).

### Your settings are saved

ClipClaw saves your options every time you change one, and they come back next time you open it. Three options are the exception. **Live stream**, **Use cookies from** and **Only part of the video** are always off when the app opens, so a setting from last time never changes a download by surprise. ClipClaw does remember the choices under Live stream, which browser you picked for cookies, and whether you left the tools list and the advanced options open.

## Every option, one by one

The Options box has two parts. The main options are always on screen. The advanced options sit behind **Show advanced options**. Options that don't apply to your current choices turn grey, so you can always see which ones count.

### Convert to 1080p50 (MP4)

On by default. ClipClaw downloads the best stream up to 1080p and re-encodes it to 1920x1080 at 50 frames per second, as H.264 video with AAC audio. The result plays on nearly any TV, phone or editing program.

Videos that aren't 16:9 get black bars instead of being cropped or stretched. A video filmed at 25 or 50 fps converts cleanly. A 30 or 60 fps video has frames repeated or dropped to reach 50, which can look slightly uneven on smooth camera pans.

### Vertical videos: Rotate or Pillarbox

These only work while **Convert to 1080p50** is on. They decide what happens to a portrait video, like a phone clip or a YouTube Short.

- **Rotate to fill the frame** (the default) turns the video 90 degrees clockwise so it fills the whole landscape frame. Use this if you'll watch it on a screen you can turn.
- **Pillarbox (black bars)** keeps the video upright in the middle of the frame with black bars on both sides.

### Use the graphics card when it can (faster)

On by default. It only counts when you're converting, burning in subtitles or cutting part of a video.

The first time you convert in a session, ClipClaw tests the video encoders on your graphics card with a one-second clip and uses the first one that works. The log tells you which one it picked.

| System | Encoders tried, in order |
|---|---|
| Windows | NVIDIA (NVENC), Intel Quick Sync, AMD (AMF) |
| Linux | NVIDIA (NVENC), Intel Quick Sync |
| macOS | VideoToolbox |

If none works, or one fails partway through a video, ClipClaw switches to the x264 encoder on your CPU and keeps using it until you restart the app. Graphics card encoders make slightly bigger files for the same picture quality. Turn this off if file size matters more than speed.

The box is greyed out while conversion is off, but its setting still applies when you cut part of a video.

### Without conversion: Highest quality available or Highest available MP4

These two choices only work when **Convert to 1080p50** is off. Untick the conversion box and they light up, and the Vertical videos choices turn grey.

- **Highest quality available** (the default) gets the best video and audio the site offers, whatever the format. On YouTube that's often WebM or MKV, and it can be 4K or higher.
- **Highest available MP4** gets the best MP4 stream. If the site has no MP4, ClipClaw downloads the best format and repackages it as MP4 without re-encoding.

![Conversion off: the quality choices light up and the vertical video choices turn grey](screenshots/convert-off.png)

### Audio only: MP3 or M4A (AAC)

Tick **Audio only** to save just the sound. Conversion, subtitles and the quality choices turn grey, because they don't apply to audio.

- **MP3** (the default) re-encodes the audio at the highest variable bitrate quality. Pick this if you need it to play on older devices.
- **M4A (AAC)** keeps the site's own AAC audio exactly as it is when there is one, so nothing is re-encoded and the quality stays the same as the source.

![Audio only ticked with M4A selected; conversion and quality options are grey](screenshots/audio-only.png)

### Live stream

Tick **Live stream** to record a stream that's live now, or one that's about to start. Its choices fold out under it, and the window gets taller to fit them. Nothing above them moves and the window doesn't get wider. Untick it and they fold away again. Either way the window changes in one step. The box is off every time you open the app, but the choices under it are remembered.

![Live stream ticked, with its choices folded out](screenshots/live-stream.png)

**Start recording:**

- **From now** (the default) records from the moment you press Download.
- **From the start** records from the moment the stream began, even if it started an hour ago. This works on YouTube. On Twitch it only works if the streamer saves past broadcasts; if they don't, the log says so and the recording starts from now. On other sites it always starts from now.

**Wait until it starts (checks every 30 seconds)** is for a stream or premiere that hasn't started yet. ClipClaw checks the link every 30 seconds and starts recording as soon as it goes live. The status line counts down to the next check. On Twitch, paste the channel link, like `twitch.tv/name`. Without this box, a stream that hasn't started fails straight away.

**Convert with ffmpeg when it ends** turns the recording into a friendlier file once it's finished. It follows the options above it:

| Your options | You get |
|---|---|
| **Convert to 1080p50** ticked | A 1080p50 MP4, the same as any other download |
| **Audio only** ticked | An MP3 or M4A |
| Neither | An MP4 with the video and audio copied as they are, which takes a minute or two even for a long stream |

The recording is deleted once the converted file is saved. If the conversion fails, or you press Cancel while it runs, you keep the recording.

**Split into blocks of [10] minutes** saves the recording as a row of shorter files instead of one long one. They're numbered in order: `My stream 2026-12-16 21_04 [abc123] 001.mp4`, then `002.mp4`, and so on. Type how long you want each block, from 1 to 720 minutes (12 hours). The minutes box is grey until you tick it.

- Each block starts on a keyframe, the point where a video can start cleanly. Live streams usually send one every 2 to 4 seconds, so a 10-minute block can come out at 9:58 or 10:03.
- Every frame and every bit of sound goes into exactly one block, and each block's sound starts with its first picture. Put the blocks one after the other on your editor's timeline and nothing is missing or repeated: the pictures join to the frame, and the sound to within a sample.
- With **From now**, each block is finished while the stream records, a few seconds into the next block, so you can open the finished ones before the stream ends. Until then it's saved as `... 003.part.ts`, which VLC can play. With **From the start**, ClipClaw records one file and cuts it into blocks once the recording ends. That's because YouTube sends the video and sound of those recordings separately, and they're only joined at the end.
- **Stop recording** and a dropped connection keep every block recorded so far, all finished. The last block is just shorter. **Cancel** keeps them too, but stops straight away, so the last block or two can be left as `.part.ts`. **Convert leftover recordings** finishes them.
- With **Convert with ffmpeg when it ends** also ticked, each block is converted on its own once the recording ends. An MP4 with the video and sound copied, or an M4A, joins exactly. A 1080p50 MP4 or an MP3 is re-encoded block by block, so each join can be out by up to one frame or a few hundredths of a second of sound.

**Save the blocks as MP4** is on unless you untick it. It shows under Split into blocks of, and it's grey until you tick that. Each block is copied into an MP4, not re-encoded, so it takes a second or two and the picture and sound are exactly what the stream sent. Editing programs like EDIUS and Grass Valley Stratus read MP4 more readily than MPEG-TS, and each block's timestamps start at 0. Untick it to keep the blocks as `.ts`. They still join exactly.

**Also join the blocks into one file when it ends** is off unless you tick it. It shows under Save the blocks as MP4, and it's grey until you tick Split into blocks of. Once the recording ends and every block is finished, ffmpeg copies the blocks one after the other into one more file, named like the blocks without the number: `My stream 2026-12-16 21_04 [abc123].mp4`. You keep the blocks as well.

- Nothing is re-encoded, so it takes about as long as copying the files, and the joined file is exact: every picture and every bit of sound, at the same times as in the blocks, with nothing missing or repeated at the joins.
- It needs as much free space again as the blocks take, since it's a second copy.
- `.ts` blocks are joined into an MP4, so Convert leftover recordings never mistakes the joined file for a recording that stopped partway. A stream in a format MP4 can't hold is joined into an MKV instead.
- With **Convert with ffmpeg when it ends** also ticked, the blocks are joined first, and then the joined file is converted the same way as the blocks. So a 1080p50 conversion runs twice, once block by block and once for the joined file, and takes about twice as long. The joined file is still exact, because it's converted in one go.
- If the recording made only one block, there's nothing to join. If the blocks can't be joined, the log says why and the blocks are kept.

**Convert leftover recordings** is for a recording that stopped partway and was never converted: ClipClaw was closed, the computer restarted, or you pressed Cancel. Press it and ClipClaw looks in your Save to folder (not the folders inside it) for:

- blocks that were never finished (`... 003.part.ts`),
- whole recordings saved as `.ts`,
- recordings yt-dlp was still writing, which end in `.part`.

It lists what it found and asks before it starts. Blocks are finished first, so they join exactly. With **Also join the blocks into one file when it ends** ticked, each recording's blocks are then joined too. Then each recording is converted the way **Convert with ffmpeg when it ends** would. If that box isn't ticked, they're copied into MP4s without re-encoding. Each recording is deleted once its converted copy is saved. The button is grey while a download or recording runs.

Leave **Convert with ffmpeg when it ends** unticked to keep the recording as it is. ClipClaw always records live streams as MPEG-TS (`.ts`). A `.ts` file plays even when the recording stops early, so you can open it in VLC while it's still recording, and a dropped connection never leaves you with a broken file. Some editing programs don't open `.ts` files, so tick the box if you'll edit the video.

**Ads on Twitch.** Twitch puts its ads into the stream itself, and they can reach ClipClaw without the settings their pictures were made with, so ffmpeg reads them with the stream's own settings and they come out as smeared coloured blocks. ClipClaw checks every picture of a live recording and puts a black screen over those ad pictures, with silence, for exactly as long as the ad ran. Everything after the ad stays at the time it was streamed.

![The Ad Removed screen, with the time the stream resumes](screenshots/ad-removed.png)

The screen gives you the time to jump to:

- **One file:** "Stream resumes at 9:29". Go to 9:29 in your player and you land on the last moment of the black screen, less than a second before the stream comes back.
- **Blocks:** the time in the block where the stream comes back, then the time in the joined file. "Stream resumes at 6:29 in block 002" means `... 002.mp4` at 6:29, and "16:29 in the whole recording" is for the file **Also join the blocks into one file when it ends** makes. If the stream comes back in block 001 the two are the same, so you see one time.

The log says where the screen is, for example:

`Put an "Ad Removed" screen over pictures that can't be shown, from 6:28 to 9:29 in the recording. On Twitch that's an ad break.`

- The recording is written up to the start of the ad, then waits until the ad is over, because the screen needs the time it ended. A `.ts` you're watching while it records stands still for that long, and nothing is lost.
- If the recording stops during an ad, or an ad runs longer than 15 minutes, the screen says "Ad Removed" with no time.
- Nothing is re-encoded for this. The screen adds about 8 MB a minute to a 1080p recording, usually much less than the ad itself.
- A few streams use a kind of video ClipClaw can't write the screen for (10-bit, for example). There it cuts the ad out and closes the gap, and the log says "Left out 3:01 of pictures that can't be shown".
- An ad that arrives with its own settings plays properly, so it stays in the recording.
- An ad at the very start of a recording, before any of the stream's own pictures, is kept as it came, because there's nothing yet to check it against. ClipClaw only covers pictures when the same settings have already worked for the stream.
- While the ad plays, yt-dlp's ffmpeg writes hundreds of lines like `[NULL @ 0000…] illegal memory management control operation` and `reference count 3 overflow`. ClipClaw keeps them out of the log, even with **Show yt-dlp's own messages** ticked, and writes one line in their place: "ffmpeg found pictures in the stream it can't read."
- If you have Twitch Turbo, or subscribe to the channel, signing in with **Use cookies from** may get you the stream without ads, the same as in your browser.

A recording runs until the stream ends or you press **Stop recording** (see below). **Only part of the video** and **Burn in subtitles** turn grey while Live stream is ticked, because they don't work on a stream that's still going.

### Show advanced options

Press **Show advanced options** to open five more options. The window grows taller to fit them, and the button changes to **Hide advanced options**. Nothing above them moves and the window doesn't get wider, because the Options box always keeps room for them. Their boxes start in line with the choices above. The window changes in one step, so you never see the options half laid out. ClipClaw remembers whether you left it open.

![Advanced options open](screenshots/advanced-open.png)

### Audio language

Some videos have more than one audio track, for example a YouTube video with dubbed audio. Pick a language here to get that track. The default is **Original language**.

If a video has no track in the language you picked, you get the original audio and the log says so. A language also matches its regional versions, so Spanish (es) finds Latin American (es-419) and European (es-ES) audio too. This setting works with Audio only as well.

![The Audio language list before a lookup](screenshots/audio-language-list.png)

### Find this video's languages

The language lists start with 32 common languages. To see what one video actually has, paste its link and press **Find this video's languages**. The button says "Looking..." while it runs.

When it's done, the log lists the audio tracks and subtitles it found, and those languages move to the top of both lists, marked "in this video". The original audio is marked "original". If you have several links in the box, only the first one is looked up, but the language you pick applies to every link.

![After Find this video's languages: the video's own languages at the top, marked in this video (example data)](screenshots/languages-found.png)

### Burn in subtitles

Tick **Burn in subtitles** and pick a language to draw the subtitles into the picture. They'll show in every player, but you can't turn them off afterwards. The default language is English.

- With **Convert to 1080p50** on, the subtitles go in during the conversion, so it costs no extra time.
- With conversion off, ClipClaw re-encodes the video once more at its own size and frame rate. The audio is copied untouched. A WebM download becomes an MKV file.

If a video has no subtitles in that language, it's saved without them and the log says so. YouTube's automatic captions normally scroll and show each line twice. ClipClaw tidies them so each line appears once.

![Burn in subtitles ticked with the subtitle language list open](screenshots/subtitles-list.png)

### Use auto-generated captions if needed

On by default, and only active while **Burn in subtitles** is ticked. When a video has no proper subtitles in your language, ClipClaw uses the site's automatic captions instead. On YouTube that includes automatic translations. Untick it if you only want subtitles a person wrote.

### Download whole playlists and channels

Off by default. With it off, a link like `watch?v=...&list=...` gets only that one video, even though it's part of a playlist.

Turn it on and ClipClaw first asks for the list of videos in each playlist or channel link, then downloads them one at a time. The status line shows your place, like `[3/12]`. Each video can fail, be cancelled or be retried on its own. Reading the list adds a few seconds per link, so leave this off when you're only downloading single videos.

### Use gallery-dl, you-get and Instaloader when they suit a link better

On by default. yt-dlp is built for video, so ClipClaw sends some links to a tool that suits them better. Untick it and every link goes to yt-dlp, and ClipClaw stops checking those three tools for updates. Tick it again and ClipClaw installs them straight away if they aren't there yet.

### Which tool gets each link

The grey name beside each link in the Video links box is the tool that will download it. A second name after a slash is the tool that takes over if the first one fails. For example, `yt-dlp/gallery-dl` next to an X post means yt-dlp tries first, and if the post only has pictures, gallery-dl saves them.

![Three links with the tool for each one beside it](screenshots/link-tools.png)

| Link | Beside it | Why |
|---|---|---|
| Pixiv | gallery-dl | yt-dlp can't read Pixiv at all, so no other tool takes over. Sign in to Pixiv once first (see [Sign in to Pixiv](#sign-in-to-pixiv)). |
| DeviantArt, ArtStation, Danbooru, Gelbooru, Safebooru, e621, Wallhaven, Behance, imgbox | gallery-dl/yt-dlp | These are picture sites. yt-dlp has no way to save the pictures. |
| Imgur albums (`imgur.com/a/...`, `imgur.com/gallery/...`), Reddit galleries (`reddit.com/gallery/...`), and direct links to a picture on `i.imgur.com` or `i.redd.it` | gallery-dl/yt-dlp | The same: they're pictures. |
| X (Twitter), Reddit posts, Tumblr, Flickr, single Imgur posts, Pinterest, Bluesky | yt-dlp/gallery-dl | yt-dlp saves the video when there is one. gallery-dl takes over for posts with only pictures. |
| Instagram profiles (`instagram.com/name/`), posts (`instagram.com/p/...`) and stories | Instaloader/yt-dlp | Instaloader saves every picture and video of a post or profile. yt-dlp only saves videos, and its profile support is broken. |
| Instagram reels (`instagram.com/reel/...`) | yt-dlp/Instaloader | A reel is one video, which yt-dlp does well. |
| Youku, iQiyi, Mango TV, Tencent Video, Sohu, LeTV | you-get/yt-dlp | yt-dlp's support for these sites often breaks when they change their players. |
| Bilibili, AcFun, Douyin, Ixigua, Weibo, Kuaishou | yt-dlp/you-get | yt-dlp handles these well, so it goes first. |
| Anything else | yt-dlp | If yt-dlp says it doesn't support the link at all ("Unsupported URL"), gallery-dl gets a try, since it knows hundreds of other sites. |

With **Live stream** ticked, every link goes to yt-dlp. The log says when one tool hands a link to the next, for example "yt-dlp couldn't download this link, so trying gallery-dl."

Bilibili links copied from its English site have `/en/` in them, like `bilibili.com/en/video/BV12GCjznEoG/`, and usually a long tail of tracking codes such as `?trackid=...&spm_id_from=...`. Neither tool reads that form. ClipClaw takes the `/en/` and the tracking codes out before it starts, and the log shows the link it used, for example "Tidied the link to https://www.bilibili.com/video/BV12GCjznEoG/". The part number (`?p=2`) and start time (`?t=21`) stay.

### What the other options do with them

- **Convert to 1080p50** and **Audio only** work as usual on every video the other tools save. With **Audio only**, pictures are left out and the log says how many.
- **Use cookies from** goes to gallery-dl and Instaloader too. Instagram usually needs it: sign in to Instagram in your browser first. you-get doesn't use cookies.
- **Download whole playlists and channels** makes you-get download a playlist. gallery-dl and Instaloader always save a whole gallery or profile, because that's what the link is.
- **Audio language**, **Burn in subtitles** and **Only part of the video** only work with yt-dlp. With one of them on, the log says the other tool saves the whole thing as it comes.

Pictures and videos go into folders inside your Save to folder, so a gallery stays together: gallery-dl makes a folder for the site and one for the gallery, and Instaloader saves into `Instagram` and a folder for each account. Run the same link again and both skip the files you already have.

### Use cookies from

Some videos only play when you're signed in: age-restricted YouTube videos, members-only videos and paywalled news videos. To get them:

1. Sign in to the site in your browser.
2. Tick **Use cookies from** and pick that browser from the list.
3. Download as normal. yt-dlp reads your sign-in cookies from the browser.

The list has Firefox, Chrome, Edge, Brave, Opera, Vivaldi and Chromium, plus Safari on a Mac. Firefox works best on every system. gallery-dl and Instaloader read the same browser (see [What the other options do with them](#what-the-other-options-do-with-them)). On Windows, Chrome, Edge and other Chromium browsers lock and encrypt their cookies in a way yt-dlp often can't read. If that happens, the log says "ClipClaw couldn't read your Chrome cookies" (or whichever browser you picked), and you'll need Firefox for that site. If it says "ClipClaw found no Firefox cookies on this computer", install Firefox, open it and sign in to the site there first.

The cookies stay on your computer and only go to the video site. ClipClaw never stores or sends them anywhere else. The box is unticked every time you open the app.

![Use cookies from ticked with the browser list open](screenshots/cookies-list.png)

### Sign in to Pixiv

gallery-dl only reads Pixiv with a sign-in from Pixiv's phone app, so Pixiv links fail until you've done this once. Without it the log says "Pixiv needs you to sign in once before ClipClaw can download from it." The note beside the button says whether you're signed in, for example "Signed in as someone."

1. Open the advanced options and press **Sign in to Pixiv**. A small window opens with the steps.
2. Press **Open Pixiv sign-in**. Your browser opens Pixiv's sign-in page.
3. Sign in with your Pixiv account, the same way you would on Pixiv's website.
4. On Windows, your browser then asks whether to open a program for the pixiv link. It may call it Python or pythonw. Allow it. ClipClaw finishes by itself and the window says "Signed in as" and your Pixiv name.
5. Press **Close**, then press **Retry failed** or download your Pixiv links again.

![The Sign in to Pixiv window](screenshots/pixiv-sign-in.png)

If nothing happens after you sign in and the page stays blank, or you're on a Mac or Linux, copy the sign-in code by hand. You have about 30 seconds once you've signed in, so read these steps first:

1. Press **Open Pixiv sign-in** again. A code only works with the newest page ClipClaw opened.
2. Before you sign in, press F12 to open the browser's developer tools, and pick the **Network** tab.
3. Sign in. The page goes blank.
4. In the Network list, find the last line that starts with `callback?state=`. Right-click it and pick **Copy**, then **Copy URL** in Chrome or Edge, or **Copy Value**, then **Copy URL** in Firefox.
5. ClipClaw spots the copied address on the clipboard and signs in by itself. You can also paste it into **Or paste it here** and press **Finish**.

If the window says "Pixiv didn't accept the code", it took more than 30 seconds. Start again from step 1.

You only sign in once. ClipClaw keeps the sign-in in `pixiv-login.json` in its settings folder and gives it to gallery-dl for Pixiv links only. It never sees your password: you type that into Pixiv's own page. To remove it, press **Sign in to Pixiv** and then **Sign out**.

On Windows, ClipClaw is the program for pixiv links only while the sign-in window is open. It removes that setting again when you close the window, and it leaves the setting alone if another program, such as a Pixiv app, already has it.

Some Pixiv works marked R-18 only show up for a signed-in browser. To get those too, sign in to Pixiv in your browser and tick **Use cookies from**. Without it, the log says "Pixiv: to get works marked R-18 as well, sign in to Pixiv in your browser and tick Use cookies from."

### Reddit

Paste the post's link, such as `reddit.com/r/videos/comments/...`. In 2026 Reddit stopped giving a post's details to visitors who aren't signed in. When that happens, ClipClaw reads the page Reddit makes for other websites to show the post in, and the log says "Reddit wants a sign-in for the post's details, so reading the page it makes for other websites." If that has nothing, it tries the post's ordinary web page. If the post has a video, yt-dlp saves it. If it has pictures, gallery-dl saves them into `reddit` and a folder for the subreddit.

Reddit sometimes refuses those pages too, and the log says what it sent, such as "a robot check". ClipClaw doesn't get around robot checks. The download then fails with "Reddit only shows this post to people who are signed in, or it's turning away your connection." To get the post anyway:

1. Install Firefox if you don't have it, and sign in to Reddit in it.
2. In ClipClaw, open the advanced options, tick **Use cookies from** and pick Firefox.
3. Press **Retry failed**.

If ClipClaw can't read the cookies you picked, it tries the Reddit link without them before it gives up.

Private and quarantined subreddits always need a sign-in, with an account that can open them.

You can also paste a direct video link, such as `v.redd.it/abc123def4567`. These don't need a sign-in, but the quality may stop at 720p, and the file is called "Reddit video" with the video's code, because the link carries no title.

### Only part of the video

Tick **Only part of the video, from** and type a start and end time. You can use seconds (`90`), minutes and seconds (`1:30`) or hours, minutes and seconds (`1:02:03`).

- Leave the start blank to begin at 0:00.
- Leave the end blank to go to the end of the video.
- The times apply to every link in the box.

The cut is exact to the frame, so the clip is re-encoded. With conversion off and **Highest quality available**, clips are saved as MKV with H.264, because re-encoding to WebM is very slow. The file name gets the times added, for example `[1m00s-2m30s]`, so a clip never replaces the full video.

If the end time comes before the start, ClipClaw tells you and doesn't start. If you tick the box but leave both times blank, it asks you to type a time or untick the box. This option is off and blank every time you open the app.

![Only part of the video, from 1:00 to 2:30](screenshots/part-of-video.png)

### The summary next to Show advanced options

When the advanced options are hidden, the grey text next to the button lists any of them that are switched on, for example "On: Spanish audio, English subtitles burned in, whole playlists, only part of the video". A hidden setting can't change a download without you noticing. A long list wraps onto a second line instead of making the window wider.

![Advanced options hidden, with the On: summary next to the button](screenshots/advanced-summary.png)

## Progress, the log, Cancel and Retry failed

### The status line and progress bar

The line under the buttons shows the step that's running now, a percentage and the time left. The bar to the right of the buttons fills up to match. With more than one link, the line starts with your place in the batch, like `[1/3]`.

You'll see these steps, depending on your options:

| Status line says | What's happening |
|---|---|
| Reading link 1 of 3... | Playlists are on and ClipClaw is listing the videos in each link. |
| Downloading | yt-dlp is downloading the video and audio. The line also shows the speed. |
| Cutting the clip | Only part of the video is on and the clip is being cut and re-encoded. |
| Waiting for the stream to start. Next check in 00:00:21 | Live stream and Wait until it starts are ticked, and the stream hasn't started yet. |
| Recording  12:34  85.2 MB | A live stream is recording: how long so far and how big the file is. The bar moves back and forth, because nobody knows when the stream will end. |
| Converting to 1080p50 | ffmpeg is converting the video. |
| Burning in subtitles | Conversion is off and the subtitles are being drawn into the picture. |
| Finished: 3 saved | Every link worked. |
| Finished: 2 saved, 1 failed (see log, or press Retry failed) | Some links failed. |

If yt-dlp can't tell how long a video is, the line shows how much is done (for example "1:20 done") instead of a percentage.

![Downloading the first of three links, with speed, time left and percentage (example data)](screenshots/downloading.png)

### The log

The box under the status line describes each step in plain words. Instead of yt-dlp's "Downloading tv samsung player API JSON", you see "Asking YouTube which formats it offers, posing as its Samsung TV app." Warnings and errors always show exactly as yt-dlp wrote them, so you can search for them online. The one exception is ffmpeg's flood of messages about a Twitch ad's pictures, which is replaced by one line (see **Ads on Twitch**).

When a download finishes, the log lists the full path of every file it saved.

![Converting to 1080p50 with the graphics card, as the plain-words log shows it (example data)](screenshots/converting.png)

### Show yt-dlp's own messages

Tick this box under the log to see yt-dlp's original lines instead of the plain versions. The whole log redraws at once, so you can switch back and forth at any time. This is handy when you're asking for help on a forum or comparing with yt-dlp's documentation. Bug reports always include the original lines, whichever view you have on.

![The same log with Show yt-dlp's own messages ticked](screenshots/raw-log.png)

### Cancel

**Cancel** lights up while a download is running. Press it to stop the current download and skip the rest of the batch. The status line says "Cancelling..." while yt-dlp and ffmpeg stop, then the log says "Cancelled." ClipClaw deletes its unfinished temporary files.

Closing the window mid-download does the same thing. ClipClaw waits up to 10 seconds for the download to stop and clean up before it closes.

### Stop recording

While a live stream records, or waits to start, the Cancel button says **Stop recording**. Press it to end the recording and keep everything recorded so far. If **Convert with ffmpeg when it ends** is ticked, the conversion starts next, and the button goes back to Cancel. Any other links in the box are skipped.

If you close the window or press Cancel during the conversion instead, the recording is still kept, and the log says where it is. A recording that stops because the connection dropped is kept too.

![Recording a live stream: the button says Stop recording and the status line shows the time and size so far (example data)](screenshots/recording.png)

### Retry failed

If some links in a batch fail, the button under Cancel changes to **Retry failed (1)**, with the number of failed links. Press it and ClipClaw replaces the contents of the link box with just the failed links and downloads them again. The links that worked aren't touched.

With playlists on, only the videos that failed are retried, not the whole playlist. Each failure is also written in the log, starting with "Failed:", so you can see what went wrong before you retry.

![Finished with 2 saved and 1 failed; Retry failed (1) is lit (example data)](screenshots/retry-failed.png)

## Reporting bugs and asking for features

Press **Bugs / feature requests** at the bottom right of the window. A small form opens.

1. Pick **Bug** or **Feature request**.
2. Type what happened, or what you'd like. If it's about a download, paste the video link.
3. Add your name if you want a reply that uses it. It's optional, and ClipClaw remembers it for next time.
4. Leave **Include the log of this session** ticked if it's a bug. It adds the newest lines of the log, with your home folder shown as `~`. The box is grey if the log is empty.
5. Press **Send**. A message confirms it went through. If it didn't, you'll see why, and your text stays in the form so you can try again.

The grey line above the warning shows what ClipClaw adds on its own: your username, the ClipClaw version, your operating system and your Python version. Your message, the log and those details are encrypted so only the developer can read them. The report's title and the name you typed are public.

![The Bugs / feature requests form](screenshots/feedback.png)

## Installing and first launch

ClipClaw runs on Windows, macOS and Linux.

Only download videos you have the right to download, and respect each site's terms.

### On Windows

1. Download `install-clipclaw.bat` from the ClipClaw GitHub page.
2. Double-click it. A black console window opens and works through six steps: Python, pipx, ClipClaw, your PATH, the tools, and shortcuts.
3. If you don't have Python 3.10 or newer, it installs Python 3.14 for you with winget.
4. Near the end it asks whether you want a desktop shortcut. A Start menu shortcut is always added.

You don't need admin rights. You can run the same file again later to update ClipClaw.

In step 3 the installer reads PyPI's list of releases and installs the newest one straight from its download link, so it gets a new release as soon as the app can see it. The window says which version it's installing, for example "Newest ClipClaw on PyPI: 0.2.11". If it can't read that list after three tries, it installs through pip's usual package index instead, which can be a few minutes behind a brand new release.

### On macOS or Linux

You need Python 3.10 or newer. Open a terminal and run one of these:

```
pipx install clipclaw
```

```
pip install clipclaw
```

Then start it with `clipclaw` (or `python -m clipclaw`).

On Linux, if you see `No module named tkinter`, install the window toolkit first: `sudo apt install python3-tk` on Debian or Ubuntu, or `sudo dnf install python3-tkinter` on Fedora.

### The first launch

The first time you open ClipClaw it downloads about 150 MB of helper tools: yt-dlp, ffmpeg, ffprobe and deno, then about 25 MB more for gallery-dl, you-get and Instaloader. Give it a minute or two. The Download button stays grey until they're in place, and the status line shows each download, for example "Downloading ffmpeg: 42.2 of 98.3 MB".

![First launch: the tools are downloading and the Download button is grey](screenshots/first-launch.png)

Once everything is installed, the status line changes to "Ready" and the Download button turns blue. Later launches only check for updates, which takes a few seconds.

![Ready: the Download button is blue, and Check for updates and Guide sit at the top right](screenshots/ready.png)

The tools go in your user folder, so they never touch the rest of the system:

| System | Tools folder |
|---|---|
| Windows | `%LOCALAPPDATA%\clipclaw\bin` |
| macOS | `~/Library/Application Support/clipclaw/bin` |
| Linux | `~/.local/share/clipclaw/bin` |

gallery-dl, you-get and Instaloader go next to it, in a folder called `pylib` instead of `bin`. If your Python has no pip, ClipClaw keeps the pip it downloads in a `pip` folder there too.

## Keeping tools up to date

Every time you open ClipClaw, it first checks for a new version of itself, then checks its seven helper tools and installs any tool update on its own. You don't have to do anything unless a new ClipClaw is out (see [Updating ClipClaw itself](#updating-clipclaw-itself)).

### Show tools and versions

The list of tools is hidden to keep the window small. Press **Show tools and versions** at the top left to open the Tools box, and the button changes to **Hide tools and versions**. The window grows taller to fit the list, in one step. ClipClaw remembers whether you left it open.

![The Tools box open, with every tool up to date](screenshots/tools-open.png)

### The flags next to the button

While the list is hidden, coloured text next to the button tells you about anything that needs your attention, so a problem never hides behind the button. When everything is fine, there's no text at all.

| Flag | Colour | What it means |
|---|---|---|
| deno missing | Red | ClipClaw has no copy of that tool. If it's yt-dlp, ffmpeg or ffprobe, you can't download until it's installed. |
| Tools missing | Red | None of the tools could be installed, usually because you're offline on the first launch. |
| Tool check failed | Red | The check stopped with an unexpected error. Press **Check for updates** to try again. |
| yt-dlp couldn't update | Amber | The update failed, so that tool may be out of date. ClipClaw keeps using the copy it already has. |
| Tools couldn't update | Amber | Every tool update failed, usually because you're offline. |
| ClipClaw 0.2.6 available | Amber | A newer ClipClaw is out. |

![Tools hidden, with a red flag for a missing tool and an amber flag for an update that failed (example data)](screenshots/tools-flag.png)

Open the list to see the details.

### Reading the Tools box

Each line in the Tools box shows the installed version and a short status in brackets. The colour tells you if anything needs your attention.

| Status | Colour | What it means |
|---|---|---|
| Waiting... | Grey | ClipClaw is checking for a new version of itself first, or waiting for you to answer the "ClipClaw update" window. |
| Checking... | Grey | The check is still running. |
| Up to date | Green | You have the newest version. |
| Installed or Updated | Green | ClipClaw just downloaded a new copy. |
| Off: tick Use gallery-dl, you-get and Instaloader | Grey | You turned those three tools off, so ClipClaw doesn't check them. While they're off, they never raise a flag. |
| Using the system copy | Amber | There's no official build for your computer, so ClipClaw uses the copy it found on your PATH. |
| An error message | Amber | The update failed, often because you're offline. ClipClaw keeps using the copy it already has. |
| No build for ... Install it yourself. | Red | There's no official build and no copy on your PATH. Install that tool yourself. |
| Any other red message | Red | The tool couldn't be downloaded and there's no copy to fall back on. A long message wraps onto more lines. |
| pip isn't installed for the Python ClipClaw runs on, and ClipClaw couldn't download it from PyPI | Red | gallery-dl, you-get and Instaloader are installed with pip. Your Python has no pip, and ClipClaw couldn't fetch its own copy either, usually because you're offline. yt-dlp still gets every link. Press **Check for updates** once you're back online, or untick **Use gallery-dl, you-get and Instaloader when they suit a link better** to clear the flag. |

The ClipClaw line works the same way. It can also say "0.2.6 available" in amber when a newer ClipClaw is out, or "Couldn't check. Are you offline?" if it couldn't reach PyPI.

### Check for updates

Press **Check for updates** at the top right of the window, next to **Guide**, to run the whole check again without restarting. It checks ClipClaw first, then the seven tools, the same way it does when it opens. The button is greyed out while a download or another check is running.

If you press it and ClipClaw is already the newest version, the log says so, for example "ClipClaw 0.2.5 is the newest version."

### Updating ClipClaw itself

When a newer ClipClaw is out, a small window called "ClipClaw update" opens as soon as ClipClaw finds it. The tools aren't checked until you pick **Update** or **Stay on**, so a tool download never gets cut short by ClipClaw restarting. The tool lines say "Waiting..." and the buttons stay grey until you choose.

- **Update** installs the new version. On Windows, ClipClaw closes and the installer runs again in a new window. It only reinstalls ClipClaw and skips the other steps. It installs the exact version the update window named, and says so: "Installing the version ClipClaw offered: 0.2.11". On macOS and Linux, ClipClaw upgrades itself with pip, then asks "Restart now to use it?"
- **Stay on 0.2.5** (or whatever version you have) closes the window and goes on to check the tools. Closing the window with its X or pressing Esc does the same. You'll be asked again next time you open the app.

If the ClipClaw update fails, or you choose not to restart yet, ClipClaw goes on to check the tools.

![The ClipClaw update window with Update and Stay on buttons (example version)](screenshots/update-offer.png)

You can also update by hand. On Windows, run `install-clipclaw.bat` again. On macOS and Linux, run `pipx upgrade clipclaw` if you installed with pipx.

### How the tools are checked

Every tool comes from its official release page over HTTPS and is checked against its published SHA-256 checksum before it's installed. For yt-dlp, ClipClaw also checks the digital signature on the checksum file against yt-dlp's signing key, which is built into the app. A download that fails any check isn't installed, and the copy you already have keeps working.

gallery-dl, you-get and Instaloader are Python programs that are only published on PyPI, the Python package index. ClipClaw asks PyPI for their newest versions, and only when one is newer does it install all three again with pip, from PyPI and nowhere else. pip checks every file against the SHA-256 checksum PyPI publishes for it, and installs only ready-made packages, so nothing is built or run while installing. The new copies go into a fresh folder that replaces the old one only once pip has finished, so a failed update never breaks the copies you have.

Your Python doesn't need pip of its own. If ClipClaw was installed with pipx and you also have uv, pipx sets ClipClaw up without pip. ClipClaw then uses the pip that came with Python, or downloads pip from PyPI, checks it against PyPI's SHA-256 checksum and keeps it in a `pip` folder next to `pylib`. The log says which one it used, for example "Your Python has no pip, so ClipClaw is using the copy that came with Python (pip-26.2.2-py3-none-any.whl)." Nothing is added to the Python ClipClaw runs on.

## Troubleshooting and common questions

**"Could not update gallery-dl, you-get and Instaloader: pip isn't installed for the Python ClipClaw runs on".** Older versions of ClipClaw needed pip inside the Python they run on, and a pipx install that used uv has none. Update ClipClaw and press **Check for updates**. Newer versions fetch their own pip when your Python has none.

**The window looked broken for a moment when a section opened or closed.** That was ClipClaw 0.2.17 and older on Windows. Update ClipClaw. Opening and closing a section now changes the window in one step, and dragging the window's edge redraws faster too.

**The Download button stays grey.** ClipClaw hasn't found yt-dlp, ffmpeg or ffprobe yet, and a red flag next to **Show tools and versions** names the missing one. The status line says "yt-dlp, ffmpeg or ffprobe is missing. Check your connection and try again." Connect to the internet and press **Check for updates**.

**I opened ClipClaw offline.** That's fine once the tools are installed. ClipClaw keeps using the copies it already has, and an amber "Tools couldn't update" flag shows until you're back online.

**The video needs me to sign in, or it says it's age-restricted.** Sign in to the site in Firefox, then tick **Use cookies from** and choose Firefox.

**The log says "ClipClaw couldn't read your Chrome cookies", or mentions the cookie database or decryption.** On Windows, Chrome, Edge and similar browsers lock and encrypt their cookies so other programs can't read them. Sign in to the site in Firefox and pick Firefox under **Use cookies from**.

**The log says "ClipClaw found no Firefox cookies on this computer".** Firefox isn't installed, or you've never opened it. Install it, open it, sign in to the site, then press **Retry failed**.

**Reddit fails with "Account authentication is required" or "You've been blocked by network security".** Update ClipClaw first, since older versions had this on every Reddit link. If it still happens, follow the steps in [Reddit](#reddit).

**My video came out without subtitles.** The video doesn't have subtitles in the language you picked. Press **Find this video's languages** to see what it has, and make sure **Use auto-generated captions if needed** is ticked.

**The audio is in the wrong language.** The video may not have a track in the language you picked, so ClipClaw kept the original. The log says so. Press **Find this video's languages** to see which tracks it has.

**Instagram says I need to log in, or Instaloader fails with "Login required".** Instagram shows very little to visitors who aren't signed in. Sign in to Instagram in Firefox, then tick **Use cookies from** and choose Firefox.

**Pixiv fails with "'refresh-token' required" or "Pixiv needs you to sign in once".** Press **Sign in to Pixiv** in the advanced options and follow the steps in [Sign in to Pixiv](#sign-in-to-pixiv). If it says "Pixiv didn't accept the saved sign-in", check that other sites download. If they do, the sign-in has ended, so sign in again.

**Pixiv says "Pixiv links need gallery-dl".** Tick **Use gallery-dl, you-get and Instaloader when they suit a link better** in the advanced options. yt-dlp can't read Pixiv.

**Pixiv or another site only gave me a few pictures, or none.** Some sites only show everything to signed-in visitors. Sign in in your browser and tick **Use cookies from**. For Pixiv, also sign in with **Sign in to Pixiv**.

**The log says "self-signed certificate in certificate chain" or "CERTIFICATE_VERIFY_FAILED".** Something on your computer or network is checking your secure connections and putting its own certificate in front of the site's. Antivirus with web or HTTPS scanning does this (Avast, AVG, Kaspersky, ESET and Bitdefender all can), and so do many work and school networks. yt-dlp carries its own list of trusted certificates, and that list doesn't include the scanner's. ClipClaw spots the error, says "Trying again with the certificates your computer trusts", and tries once more with your computer's own list, which does include it. It keeps using that list until you close ClipClaw. If the second try fails too, the log explains what's in the way: switch off the antivirus's HTTPS or web scanning for a minute, or try another network.

**you-get "finished but saved nothing".** ClipClaw 0.1.13 and earlier had this on every link sent to you-get: you-get quit before it started, because a part it only needs for YouTube was missing. Update ClipClaw. If it still happens, the lines above it in the log are you-get's own explanation.

**A link went to the wrong tool.** Untick **Use gallery-dl, you-get and Instaloader when they suit a link better** in the advanced options, and every link goes to yt-dlp.

**I pasted a playlist link but only got one video.** Open the advanced options and tick **Download whole playlists and channels**.

**Converting is slow.** Make sure **Use the graphics card when it can** is ticked, and check the log for the line that starts "Converting with". If it names x264, your graphics card's encoder didn't pass the test or failed on an earlier video. Restart ClipClaw to test it again. To skip conversion entirely, untick **Convert to 1080p50**.

**Smooth camera pans look a little jumpy.** The video was filmed at 30 or 60 fps and had to be changed to 50. Untick **Convert to 1080p50** to keep the original frame rate.

**Cutting a clip takes ages.** The clip is re-encoded so the cut is exact. On an older computer without a usable graphics card encoder, a long or 4K clip can take longer than the clip itself. The status line shows "Cutting the clip" with the time left.

**Does Live stream work on Twitch?** Yes. Paste the channel link, like `twitch.tv/name`. **Wait until it starts** works there: ClipClaw checks every 30 seconds while the channel is offline. **From the start** only works if the streamer saves past broadcasts. Twitch puts ads in the stream. ClipClaw puts an "Ad Removed" screen over the ones that can't be shown, with the time the stream resumes (see **Ads on Twitch** under Live stream).

**My Twitch recording has coloured blocks for a few minutes, or the log filled up with `[NULL @ …]` lines.** That's an ad break that reached the recording without its own picture settings, so it can't be shown. ClipClaw now puts a black "Ad Removed" screen over those pictures as it records, and the log says where. A whole `.ts` recording from before this change is checked the same way when you press **Convert leftover recordings**. Blocks already saved as MP4 aren't changed: cut the broken minutes out in your editor. They're the ad, so nothing of the stream is lost.

**Can I record a long stream in smaller files?** Yes. Tick **Split into blocks of** under Live stream and type how many minutes each file should be. The blocks join back in any video editor with nothing missing or repeated. They're MP4s unless you untick **Save the blocks as MP4**.

**Can ClipClaw put the blocks back together for me?** Yes. Tick **Also join the blocks into one file when it ends** under Split into blocks of. When the stream ends you get the blocks and one file with all of them in, copied without re-encoding.

**A recording stopped and never got converted.** Press **Convert leftover recordings** under Live stream. It finds the unconverted recordings and unfinished blocks in your Save to folder and converts them.

**My live recording is a .ts file.** That's how ClipClaw records every live stream, so a recording cut short still plays. VLC and most players open it. To get an MP4, tick **Convert with ffmpeg when it ends** before you start, or press **Convert leftover recordings** afterwards.

**Which sites work?** Every site yt-dlp supports, plus the picture and gallery sites gallery-dl supports and Instagram through Instaloader (see [Which tool gets each link](#which-tool-gets-each-link)). ClipClaw also adds support for News Corp Australia sites such as news.com.au, the Herald Sun, The Daily Telegraph and NT News. Paywalled videos still need a subscription and **Use cookies from**. [Sites ClipClaw can download from](#sites-clipclaw-can-download-from) at the end of this guide lists them all by type.

**Where are my settings stored?** In a file called `settings.json`:

| System | Settings folder |
|---|---|
| Windows | `%APPDATA%\clipclaw` |
| macOS | `~/Library/Application Support/clipclaw` |
| Linux | `~/.config/clipclaw` |

**The installer said "pip's package index gave" an older version.** The installer couldn't read PyPI's release list, so it fell back to pip's package index, and the index hadn't caught up with the newest release yet. Your copy still works. Run `install-clipclaw.bat` again in about 10 minutes, or press **Update** in ClipClaw when it offers the new version.

**Update keeps reinstalling the version I already have.** On Windows, the installer window shows "ClipClaw 0.2.13 is installed" (or whatever version you're on) instead of the new one. This can happen with ClipClaw 0.2.14 and older when you opened ClipClaw by answering Y to "Start ClipClaw now" at the end of an install. ClipClaw then carried a setting from that install window that pinned the old version. To get past it once:

1. Close ClipClaw.
2. Open it from the Start menu or your desktop shortcut.
3. Press **Update** when it offers the new version.

Versions after 0.2.14 don't pass that setting on, so this only needs doing once. If it still happens after step 3, open PowerShell and run `[Environment]::GetEnvironmentVariable("CLIPCLAW_PACKAGE", "User")`. If that prints anything, someone set it on purpose. Remove it in Settings under "Edit environment variables for your account".

**Can I stop ClipClaw checking for its own updates?** Yes. Set the environment variable `CLIPCLAW_NO_SELF_UPDATE` to `1` before starting it. The Tools box then says "Update check turned off". The helper tools still update.

## Opening this guide

Press **Guide** at the top right of the main window. The guide opens in its own window, with every section listed on the left. Click a section to jump to it. Press Escape or close the window when you're done. Pressing **Guide** again brings the same window back to the front.

![This guide in its own window, opened with the Guide button](screenshots/guide-window.png)

## About the screenshots

The screenshots show ClipClaw running on Linux, so buttons and fonts look a little different on Windows and macOS. The window layout and every label are the same. They're taken by a script that opens ClipClaw and fills it with example data, so the links, file names, versions and log lines in them are made up. The update offer and the tools flags show a made-up newer version.

## Sites ClipClaw can download from

This list has about 1,040 sites, sorted by what they mostly offer. It was made on 18 December 2026 from the lists that yt-dlp 2026.12.12, gallery-dl 1.32.22, you-get 0.4.1743 and Instaloader 4.16.1 publish. Sites change their pages all the time and the tools change with them, so a site here can stop working for a while, and new sites get added. ClipClaw keeps the tools up to date (see [Keeping tools up to date](#keeping-tools-up-to-date)), so you get each fix as soon as it's out.

- Sites with videos and sound go to yt-dlp. The picture, comic and image board sites go to gallery-dl. [Which tool gets each link](#which-tool-gets-each-link) explains the rest.
- A site that isn't here may still work, so paste the link and try. yt-dlp finds videos on many pages it has no name for, and when it can't, gallery-dl gets a try.
- Some sites need you to sign in or pay for a subscription. Sign in with your browser first, then use **Use cookies from**.
- Some sites only play their videos in their own country.
- Sites that yt-dlp marked as broken on 18 December 2026 are left out.
- Adult sites aren't listed, though yt-dlp and gallery-dl support many of them.
- For every site and every kind of page on it, see [yt-dlp's own list](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md) and [gallery-dl's own list](https://github.com/mikf/gallery-dl/blob/master/docs/supportedsites.md).

### Video sharing and social media

Sites where people upload their own videos. For X, Reddit, Tumblr, Flickr, Imgur, Pinterest and Bluesky, gallery-dl saves the pictures when a post has no video. Instagram profiles, picture posts and stories go to Instaloader. Youku, iQiyi, Mango TV, Tencent Video, Sohu, LeTV, Bilibili, AcFun, Douyin, Ixigua, Weibo and Kuaishou can also use you-get.

3Speak, 56.com, 9GAG, AcFun, Aitube (Kazakhstan), Aparat, Baidu Video, BanBye, Banned.Video, Bilibili, BitChute, Bluesky, Boosty, CDA (Poland), Chilloutzone, Coub, CrowdBunker, Dailymotion, Douyin, Dumpert, Dzen, eBaum's World, Facebook, FC2 Video, Freespeech.org, Funker530, FuyinTV, Gab, Gettr, Glide, GodResource, Imgur, Indavideo (Hungary), Instagram, Ixigua, Kakao TV, Kenh14 (Vietnam), Ku6, Kuaishou, Likee, LinkedIn, Livestreamfails, Mail.ru video, Meipai, Minds, Mocha Video (Vietnam), Mojevideo (Slovakia), MySpace, MyVideo (Georgia), MyVidster, Naver TV, Newgrounds, Niconico, Nitter, Odysee and LBRY, OK.ru, Parler, Parti, Patreon, Pear Video, PeerTube, Pinterest, Pr0gramm, Reddit, Rokfin, Rumble, Rutube, Sapo Vídeos, Shiey, Sina Video, Skeb, Snapchat Spotlight, Sohu video, StoryFire, Stream.cz, Streamable, Substack, Telegram, TikTok, Toutiao, Truth Social, Tumblr, Vbox7, Videa (Hungary), VidLii, Vimeo, VK, Weibo, WeVidi, WorldStarHipHop, Wykop, X (Twitter), Xiaohongshu, Xinpianchang, Yandex Video, Yappy, YouTube, Zapiks, Zhihu.

### Live streaming and gaming

Live streams, game clips and gaming sites. Tick **Live stream** to record a stream that's on now.

17LIVE, AliExpress Live, Allstar, Bigo Live, Bilibili Live, Caltrans traffic cameras, CHZZK, CozyTV, DLive, Douyu, GameDev.tv, GameJolt, GameSpot, GameStar, Giant Bomb, Goodgame, Gronkh.tv, Holodex, Huajiao, Huya, Hytale, IGN, Ivideon, Kick, Kukulu Live, Loco, Medal.tv, Mirrativ, MixChannel, Mixlr, Nest cameras, Nintendo, OPENREC and mellow-fan, PandaLive (Korea), Picarto, RoyaLive (Jordan), SHOWROOM, SOOP (formerly AfreecaTV), Stacommu, Steam, TapTap, TTingLive, TwitCasting, Twitch, Ustream, VK Play Live, Webcamera.pl, whowatch, Xbox Clips, YouNow.

### TV channels and broadcasters

Public and commercial TV channels, their catch-up services and their websites. Many only work from the channel's own country, and some need you to sign in.

10 (Australia), 1News (New Zealand), 24 Kanal (Ukraine), 2M (Morocco), 3Cat (Catalonia), 3sat, 5 TV (Russia), 7plus (Australia), 9Now and 9News (Australia), A&E and Lifetime, ABC (Australia) and ABC iview, ABC (US), ABC local stations (US), AbemaTV, Adult Swim, Agalega (Galicia), Aloula (Saudi Arabia), Amadeus TV, AMC Networks, America's Test Kitchen, American Heroes Channel, Animal Planet, Antenna and ANT1 (Greece), ARD Mediathek, Arte, Atresplayer (Spain), AZ Medien (Switzerland), BBC iPlayer and BBC, BET, Bibel TV, BioBioChile TV, Biography, Bravo, bTV Plus (Bulgaria), BX1 (Brussels), Canal 1 (Colombia), Canal Alpha (Switzerland), Canal Sur Más (Spain), Canal+ (France), canalc2.tv, Caracol TV Play (Colombia), CBC and CBC Gem, CCTV, Channel One Russia, Cielo TV (Italy), Comedy Central, Cooking Channel, Corus (Global TV and HGTV Canada), CRTVG (Galicia), CTV and Bell Media, Dagelijkse Kost, Dangal Play (India), Daystar, dctp.tv, Destination America, Discovery (Germany), Discovery Life, Disney, DR TV and DR Bonanza (Denmark), Duoplay (Estonia), El Trece (Argentina), ERR (Estonia), ERT and ERTFLIX (Greece), Česká televize, FilmOn, Food Network, Fox, Fox 9, FPT Play (Vietnam), France TV, Funk, Gaia, Globo, GMA Network, Go Discovery, GoPlay (Belgium), HBO, Helsinki Kanava and other Finnish local TV, Het Klokhuis, HGTV, History, hr-fernsehen, HRTi (Croatia), ICI Tou.tv, Investigation Discovery, iQiyi, Islam Channel, ITV, JOJ (Slovakia), JTBC (Korea), KiKA, La Xarxa (Catalonia), La7, LeTV, LiTV (Taiwan), LNK (Lithuania), Locipo (Japan), LRT (Lithuania), LSM Replay (Latvia), Maariv (Israel), Mango TV, MBN (Korea), MDR, MediaKlikk (Hungary), Mediaset Infinity (Italy), Mega TV (Greece), mewatch and Toggle (Singapore), MTG and Viaplay, MTV, Māori Television, Nate TV (Korea), National Geographic, NBC, NDR, NHK and NHK for School, Nick, Noovo and tv5unis (Canada), Nova (Czech Republic), Nova Play (Bulgaria), Now Canal (Portugal), NPO (Netherlands), NRK (Norway), NTV (Japan), NTV (Russia), Open TV (Greece), Outside TV, PBS and PBS Kids, Phoenix, Play Suisse, Polsat Go, Prima (Czech Republic), puhutv (Turkey), Rai and RaiPlay (Italy), RCTI+ (Indonesia), Red Bull TV, RTL (Luxembourg), RTL (Netherlands), RTP (Portugal), RTV Slovenija, RTVC (Colombia), RTVE (Spain), RTÉ (Ireland), RÚV (Iceland), S4C, SBS (Australia), SBS (Korea), Science Channel, Scripps Networks, ServusTV, Shahid, Sky (Italy), Sky Arte (Italy), Smotrim (Russia), Sohu TV, South Park, SR (Saarland), SRF and RTS (Swiss public TV), Star TV (Turkey), STV, STVR (Slovakia), SVT (Sweden), Syfy, Szeged TV, Tarang Plus (India), TBS, TBS (Japan), Tele 13 (Chile), Tele 5, Telecaribe, Telecinco and Cuatro (Spain), Telewebion (Iran), Tencent Video, TF1 and TF1+, This Old House, ThreeNow (New Zealand), TLC, Toggo, Toon Goggles, Travel Channel, TRT Çocuk, TV 2 (Denmark), TV 2 (Norway), TV Noe, TV2 Play (Hungary), TV3 Play (Baltics), TV4 (Sweden), TV5Monde, TV8 (Italy), TVA+ (Canada), TVC (Russia), TVer (Japan), TVI Player (Portugal), TVO (Ontario), TVP (Poland), Télé-Québec, USA Network, VH1, Vidio (Indonesia), VRT MAX (Belgium), VTM and Medialaan (Belgium), VTV (Vietnam), WDR, WP Pilot (Poland), Yle Areena (Finland), Youku, ZDF.

### Streaming services, films and anime

Paid and free streaming services, film archives and trailers. Most paid services need you to sign in, so use **Use cookies from**. ClipClaw can't download anything protected by DRM, which rules out Netflix, Disney+, Prime Video and most other big subscription services.

1&1 TV, Allociné trailers, Amazon miniTV, Amazon MX Player, Angel Studios, Animation Digital Network, BBV TV, Beacon, Bilibili anime, Charlie Rose, Cineteca Milano, Cineverse, Croatian Film, Culture Unplugged, CuriosityStream, Discovery+, DPlay, Dropout, Epicon, EWE TV, FilmArchiv Austria, Filmweb, Floatplane, Free TV (freetv.com), Glattvision TV, Harpodeon, HIDIVE, Historic Films, HitRecord, Hotstar, Hungama, iflix, IMDb trailers, ivi, KinoPoisk, M-net TV, Magellan TV, Massengeschmack TV, Moviepilot trailers, MySpass, Mzaalo, Nebula, NetPlus TV, Netzkino, NFB (National Film Board of Canada), Nowness, NZ On Screen, OF TV, OnDemandChina, OnDemandKorea, Osnatel TV, Paramount Press Express, peer.tv, Popcorn TV (Italy), Popcorntimes, Quantum TV, Rooster Teeth, Rotten Tomatoes trailers, RT Documentary, SAK TV, Salt TV, Sauce+, ShemarooMe, Soft White Underbelly, SonyLIV, Soviet's Closet, Star Trek, Teamcoco, The Chosen, TrueID, Tubi, Tvigle, VHX and Vimeo OTT, ViewLift, Viu, VR SQUARE, VTX TV, Waly TV, WeTV, Z-aN, Zattoo.

### News, newspapers and magazines

Videos on news sites and in online articles.

ABC News (US), Aeon, Aktuálně.cz (DVTV), Al Jazeera English, Anvato (US TV news sites), APA (Austria), Arc Publishing news sites, Bergens Tidende, BFM TV, Bild, Bloomberg, Boston Globe, Breitbart, Business Insider, BuzzFeed, CBS News and local CBS stations, CGTN, CNBC, CNN, CNN Indonesia, Condé Nast (Vogue and Wired), Corriere della Sera (RCS), CP24, Cracked, Crooks and Liars, CTS News (Taiwan), CTV News, Dagbladet, Daily Mail, Daily Wire, Democracy Now!, Der Spiegel, Detik, Digiteka (French news sites), El País, Expressen, FAZ, FiveThirtyEight, Fox News and Fox Business, franceinfo, Gazeta Wyborcza, GB News, GEDI (La Repubblica and La Stampa), Germanupa, Glomex (German news sites), Golem.de, Heise, HuffPost, Il Post, Iltalehti, Inc., Internazionale, Israel National News, Kicker, Kompas, LCI, Le Figaro, Le Monde, Life.ru, Liputan6, Mediaite, Metacritic, Mir 24, Mirror, MSN, n-tv, N1 (Balkans), NBC News and NBC local stations, NewsPicks, Newsy, Nexx (German news sites), NOS (Netherlands), NYT Cooking, NYTimes, NZ Herald, NZZ, onet.pl, Press TV, Rai News, RT, Ruptly, Seznam Zprávy, Sky News, Sky News Australia, Telegraaf, The Epoch Times, The Highwire, The Hollywood Reporter, The Intercept, The Sun, The Wall Street Journal, The Washington Post, The Weather Channel, TMZ, Toronto Star, TRT World, TruNews, TVA Nouvelles, Tweakers, UDN (Taiwan), UOL (Brazil), USA Today, Vox Media, Vísir (Iceland), Yahoo, Zetland.

ClipClaw adds News Corp Australia's sites with its own yt-dlp plugin: news.com.au, NT News, the Herald Sun, The Daily Telegraph, The Courier-Mail, The Advertiser (adelaidenow), The Mercury, the Geelong Advertiser, the Cairns Post, the Townsville Bulletin, the Gold Coast Bulletin, The Australian, The Weekly Times, CODE Sports and Kids News.

### Sport

Leagues, clubs and sports channels.

Bundesliga, DFB TV, ESPN, ESPNcricinfo, ETTU TV (table tennis), European Tour golf, Eurosport, FC Zenit, FIFA, FootyRoom, Formula 1, Fox Sports, Gaskrank (motorbikes), Masters golf, Match TV (Russia), Matchi TV, MLB, MLS, NASCAR Classics, NFHS Network, NFL, NHL, NRL Watch, Olympics, OneFootball, Peloton, Perform Group (DAZN), PGA Tour, Pinkbike, PokerGO, Premiership Rugby, SEN (Australia), Sport Europe, Sport5 (Israel), Tennis TV, UFC Fight Pass, Veo, Volej TV, Wimbledon, Win Sports (Colombia), Wrestle Universe, WWE.

### Music

Music sites, concerts and sound clips. Tick **Audio only** to save just the sound.

Apple Music, Asobi Stage, Audiodraft, Audiomack, Audius, Bandcamp, BandLab, Beatport, Bilibili music, Blerp sound clips, Clyp, Damtomo (karaoke), Digital Concert Hall (Berlin Phil), Discogs, e+ (eplus) live concerts, eggs, Epidemic Sound, Freesound, Genius, Graspop, HearThis.at, Hungama Music, Hype Machine, IDAGIO, Jamendo, JioSaavn, Last.fm, MagentaMusik, Medici.tv, Melon, Mixcloud, Monster Siren, Monstercat, MuseScore, Mx3 (Switzerland), Neko Hacker, NetEase Cloud Music, Nina Protocol, NTS Radio, Palco MP3, Philharmonie de Paris, Pia Live, Piapro, Q-dance, QQ Music, ReverbNation, Rinse FM, SampleFocus, SoundCloud, SPWN, Stage+ (Deutsche Grammophon), StreetVoice, theater complex town, Universal Music (Germany), Vevo, Weverse, Whyp, Yandex Music, Zaiko, Zing MP3.

### Podcasts, radio and audiobooks

Podcast hosts, radio stations and their archives. Tick **Audio only** to save just the sound.

Acast, ARD Audiothek, Art19, Audioboom, CamFM, CJSW, Daily Wire podcasts, Deutschlandfunk, FranceCulture, Global Player (Capital and Heart), iHeartRadio, iVoox, Libsyn, Listen Notes, LRT Radio, Mave, Megaphone, Mixlr recordings, Mujrozhlas (Czech Radio), NHK Radio, NJOY, Noice, NPR, NRK Radio podcasts, Omny.fm, OnePlace, onsen, ORF FM4, Player FM, Podbay, Podchaser, Polskie Radio, PrankCast, PRX, QingTing FM, Radiko, Radio 1 (Belgium), Radio France, Radio Kapitał, Radio Radicale, Radio Zet, Radio-Canada, Radlive, RaiPlay Sound, Ride Home, Rozhlas (Czech Radio), Rozhlas Vltava, RTL Radio (Luxembourg), RTRFM, Simplecast, Spreaker, Sveriges Radio, The Guardian podcasts, This American Life, TOK FM, TuneIn, Vocaroo, Wyborcza podcasts, Ximalaya.

### Courses, lectures and talks

Online courses, university lectures, conference talks and webinars. Paid courses need you to sign in.

Academic Earth, Adobe TV, Alura, Amara, Arnes Video (Slovenia), BerufeTV, Bilibili courses, Blackboard Collaborate, Bpb (German civic education), BrainPOP, Brilliant Pala, Cellebrite, Cisco Live, Craftsy, Cybrary, DrTalks, egghead, Fathom, Français Facile (RFI), Frontend Masters, GetCourse, GoTo Stage, InfoQ, ITProTV, JoVE, Khan Academy, Kodeco (raywenderlich.com), KTH Play, Laracasts, Learning on Screen, Lecturio, Lumni, media.ccc.de, Mediasite, Microsoft Learn and Build, MIT OpenCourseWare, MIT TechTV, NetApp, NHK for School, Nobel Prize, NRK Skole, O'Reilly (Safari Books Online), ON24, Opencast, Packt, Panopto, Platzi, Pluralsight, PyVideo, RBG TUM, @Scale, SchoolTV (Netherlands), Slideshare and SlidesLive, Stockholm University Play, Studyflix, Teachable, TED, Treehouse, TU Graz Tube, Udemy, Université de Strasbourg, UR Play (Sweden), VideoLectures.NET, Web of Stories, Webex recordings, Zoom recordings.

### Parliaments and government

Live and recorded debates and meetings.

Bundestag, C-SPAN, CPAC, European Parliament, Japanese House of Councillors, Japanese House of Representatives, KommuneTV (Norwegian council meetings), Parliament Live (UK), Parlview (Australia), TVW (Washington State), United Nations Web TV, US Senate.

### Archives, museums and libraries

Film, TV and web archives.

altCensored, Elonet (Finland), EUscreen, Ina (France), Internet Archive, Library of Congress, Moving Image Archive (Scotland), Wayback Machine, Wikimedia Commons, Yorkshire and North East Film Archive.

### Shopping and brands

Product videos on shopping sites and brand pages.

Alibaba, Amazon product and review videos, Audi MediaCenter, eBay, GoPro, Groupon, HSE (Home Shopping Europe), Kickstarter, LEGO, Shopify shops (product pictures).

### Video players and hosting services

Companies that host videos for other websites. When a page plays its video with one of these, paste the page's link and ClipClaw usually finds the video. yt-dlp also finds a plain video on most other web pages, even ones this list doesn't name.

23video, 3Q SDN, Bitmovin, Blogger and WordPress video embeds, BoxCast, Brightcove, Bunny Stream, Camtasia, Clipchamp, Cloudflare Stream, CloudyCDN, Dacast, Digiview, Elementor, Embedly, JStream, JW Player, Kaltura, Loom, MainStreaming, Mangomolo, MediaStream, Muse.ai, Mux, Piksel, Plyr, Rudo Video, Screencast-O-Matic, Screencast.com, Screencastify, ScreenRec, Sibnet, SproutVideo, Streaks, Subsplash, thePlatform, Uliza, uplynk, uStudio, VideoKen, VideoPress, Vidflex, Vidly, vids.io, Vidyard, ViMP, Viously, VOD Platform, Vox Media Volume, Webcaster, WimTV, Wistia, Zype.

### Cloud storage and file sharing

Shared links to video, audio and picture files.

Box, Catbox, CyberFile, Dropbox, filester.me, Gofile, Google Drive, Koofr, MixDrop, OneDrive and SharePoint, ownCloud and Nextcloud shares, Photobucket, pixeldrain, Tungsten, Uploadir, webmshare, Yandex Disk.

### Pictures, art and photography

gallery-dl saves the pictures on these sites. A link to a gallery, profile or search saves everything in it.

35PHOTO, 500px, Adobe Lightroom, Adobe Portfolio, AIBooru, Architizer, Are.na, ArtStation, Behance, Bluesky pictures, BOOTH, Ci-en, Civitai, Comedy Wildlife Photography Awards, Danbooru, Derpibooru, Desktopography, DeviantArt, e926, Fantia, Flickr, foriio, Fur Affinity, Furbooru, Gelbooru, Imgur albums, Inkbunny, Instagram profiles and posts, Itaku, itch.io, Kabe-uchi Room (かべうち), Konachan, Lexica, Listal, LOFTER, Mangoxo, Mastodon servers, Misskey, Naver Blog, Niconico Seiga, nijie, Pexels, PhotoVogue, Piczel, Pillowfort, Pinterest pictures, pixiv, pixivFANBOX, Pixnet, Plurk, Poipiku, Ponybooru, Reddit galleries and pictures, Safebooru, Sakugabooru, SlickPic, SmugMug, Speaker Deck, SteamGridDB, SubscribeStar, Tenor, Toyhouse, Tumblr pictures, Twibooru, Unsplash, VSCO, Wallhaven, Wallpaper Cave, Weasyl, WikiArt, X (Twitter) pictures, Xfolio, yande.re, Zerochan.

### Image hosts

gallery-dl saves the pictures from these image hosting sites.

Acidimg, ImageBam, ImageChest, ImagePond, ImageShack, ImageTwist, Imagevenue, ImgBB, imgbox, Imgclick, ImgDrive, imgpile, IMGPV, Imgspice, ImgTaxi, imgth, ImgWallet, IMX.to, JPG Fish, Lensdump, PicState, PiXhost, Postimages, Putmega, S3ND, SilverPic, TurboImageHost, Vipr.im.

### Comics, manga and webtoons

gallery-dl saves the pages as pictures. A chapter link saves that chapter, and a series link saves every chapter.

Comic Vine, Comick, Dandadan, Danke fürs Lesen, Dynasty Reader, HiperDEX, KaliScan, Keenspot, Komikcast, Madokami, Manga Fox, Manga Here, MangaDex, MangaFire, MangaFreak, MangaKakalot, MangaNato, MangaNelo, MangaPark, MangaRead, MangaReader, MangaTaro, MangaTown, Naver Webtoon, Rawkuma, Read Comic Online, Sen Manga, Tapas, TCB Scans, WEBTOON, Weeb Central, WeebDex.

### Image boards and forums

gallery-dl saves the pictures and videos in a thread or board.

2ch, 2chen, 4archive, 4chan, 4chanarchives, 4plebs, 8chan, 8kun, 94chan, Arcalive, arch.b4k.dev, Archived.Moe, Desuarchive, Endchan, Fireden, Futaba Channel, JoyReactor, Kohlchan, Palanq, Raddle, RebeccaBlackTech, Warosu.

### Blogs, wikis and other sites

gallery-dl saves the pictures and files on these sites. Stories on Archive of Our Own and pixiv novels are saved as documents.

Archive of Our Own (fan fiction), Azur Lane Wiki, Blogger and Blogspot, Bulbapedia, Fandom, HatenaBlog, Issuu (magazines), Khinsider (game soundtracks), livedoor Blog, MediaWiki sites, PidgiWiki, pixiv novels, Short links from bit.ly and t.co, Super Mario Wiki, Telegraph (telegra.ph), wiki.gg, Wikimedia and Wikispecies.
