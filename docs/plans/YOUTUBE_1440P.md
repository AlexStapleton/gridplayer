# Dual 1440p playback and recovery

## Acceptance criteria

Two authorized, on-demand YouTube videos play together at a measured 2560×1440 without a Data API key. Each has an audio track. Seeking one leaves the other advancing. A 1080p fallback counts as partial recovery only. Record the result separately for each Windows 11 machine.

The [startup report](BROWSER_STREAMS.md#youtube-startup-refusal-at-1440p) shows a server refusal. The log cannot identify its cause or prove that concurrency triggered it. Separate network recovery tests from hardware capacity tests.

## Implementation order

**0.10.0 · Phase 4 · Implemented, Windows retest pending.** The [0.9.0 reproduction](#desktop-incident-analysis-against-090) confirms two recovery defects. The cause of the initial YouTube refusal remains unknown. Both fixes passed local tests with generated media.

### 1. Prevent stale URL reuse

- [x] Start with a failing regression in [the proxy tests](../../tests/test_stream_proxy_refresh.py). Use a controlled clock. Refuse URL A, renew to B and refuse B. Resolve the page again to C within ten seconds, then refuse C. Assert that the proxy never retries B. Repeat with a late response from the first lookup.
- [x] In [the proxy server](../../gridplayer/utils/stream_proxy/server.py), track which lookup produced each mapping. Isolate each YouTube lookup so its cached results cannot overwrite newer mappings. Preserve one shared lookup for simultaneous track failures in the same lookup. Verify a different tile, header set or feed cannot inherit a refusal.
- [x] Match the exact video format and audio language before resuming a byte range. Check fresh headers and file identity. If the representation disappeared, return control to the player instead of letting `Streams.by_quality` silently substitute another file at the old offset.

### 2. Try another encoding at the requested height

- [x] In [the tile stream controller](../../gridplayer/widgets/video_block_stream.py), use the latest yt-dlp formats after a renewed video request still gets 403 before the first frame. For Best or Auto, try one distinct same-height encoding in a fresh player. Deprioritize AV1 on UHD 620 and preserve the chosen audio language.
- [x] Only then allow one lower size for Best or Auto. Preserve explicitly pinned formats. Keep the existing retry limits and clear pending recovery on close, stop or source change. Leave live streams, seeks, audio-only refusals and rate limits on their existing paths.
- [x] Make the failing `alternate` scenario pass. Offer 1080p alongside both 1440p encodings and assert zero 1080p requests when the alternate works. Refuse both 1440p options and check the permitted downgrade or final error. Verify the neighbor continues without reloading.

### 3. Verify diagnostics and release readiness

- [x] Reproduce the separate video and audio failures against 0.9.0. Verify clean playback and a single successful renewal with two generated 1440p streams.
- [x] Extend the local refused-track and height report with safe format identifiers, codec, lookup sequence, format list source and fallback outcome. Restrict the new fields to safe tokens and numbers. Debug logs distinguish fresh and shared renewals.
- [x] Add a real-app run with default automatic retries enabled. Check the request order across reloads, cancellation during renewal and the final error when every option fails. Run the [test matrix](#test-matrix) and retain the existing seek and audio checks.
- [ ] Record [Windows results](#windows-11-validation) for the Ryzen desktop first and the T490 separately. Keep any unresolved real-source failure open even if all simulated cases pass.

### 4. Validate byte ranges during seeks

**0.11.0.** The previous proxy could receive a first piece starting at byte zero and advertise it to MPV as starting at byte 123. An empty piece could also repeat the same offset. Both were reproduced with a loopback server. These cases require a partial response and do not explain the Windows startup 403.

- [x] Validate the start, end, total and declared length before rewriting a known-size partial response. Use the existing retry budget for an inconsistent first range. Keep normal full-file responses and bounded range requests on their existing paths.
- [x] Check the received byte count even without Content-Length. Stop an inconsistent transfer before fetching another piece. Verify that a later seek still returns the exact bytes in [the proxy tests](../../tests/test_stream_proxy_pieces.py).
- [x] Repeat [split-track seek renewal](../../tests/real_app/seek_renewal.py) with a neighboring MPV tile. Run with `python -m tests.real_app.run tests/real_app/seek_renewal.py --out build/seek-renewal`.

Local verification passed 345 focused tests and all five generated dual 1440p scenarios on Linux software MPV. After adding chunked body length checks, the split-track seek and dual 1440p renewal scenarios passed again.

## Windows 0.11.0 follow-up

The December 28 Windows log recorded five startup refusals for the 1440p video track (lookups 5, 6, 7, 8 and 10), each with MPV error −13 and HTTP 403. The saved default is Best. The watch-page browser rule does not apply to YouTube. No second simultaneous YouTube tile is established by this log. Its FFmpeg warnings do not identify the reason for the HTTP refusal.

Version 0.11.1 logs alternate encoding selection, lower resolution attempts, unavailable lower heights and repeated 403 responses after a downgrade. No retry limits have changed. Compare the same video alone at 1080p and Best and capture the playback report for each attempt. Keep the original upstream refusal open.

## Windows 0.11.1 follow-up

The new process recorded four initial 1440p video refusals (HTTP 403) and four automatic 1080p selections from refreshed formats. The default remained Best. The log contains no second MPV −13 or lower-quality 403 for any of those attempts. It does not establish that the server rejected 1080p, which format was selected, or why 1440p was refused. The cloud network denied the watch-page connection before it reached YouTube.

Two separate problems were reproduced locally with generated media.

- Since 0.10.0, Best used the first format at the lower height when recovering from a refusal, despite resolver order placing the highest-ranked one last. With a broken first 1080p option and a working second one, the player stopped. Version 0.11.2 respects Best within the chosen height. Auto, named selections and retry budgets are unchanged.
- A 1080p video refusal produced a second MPV −13 and another 403 line. An audio 404 after a successful 1080p video open produced the same warning-level gap as the Windows report. This is a possible explanation only. Version 0.11.2 records the final track and HTTP status separately from the initial refusal before the proxy releases them.

Next capture the final error details and playback report for the same video with Best and an explicit 1080p selection. Compare selected format, transport, first frame and audio. No raw signed links or credentials are needed.

### Reading the YouTube failure log

In 0.11.2, leave logging at Warning. Reproduce once with Best and once with 1080p selected before opening the video. Copy the lines containing `YouTube` for the affected tile from `gridplayer.log` and use **Playback Statistics → Copy report** before closing it. Review other log lines for personal information before sharing. The following fields are specific to these diagnostic entries.

- Group lines by `lookup`. Use `tile` to follow a tile across new lookups. These numbers are local to the running process. The initial attempt has `retry=0`.
- A renewal line identifies the track, HTTP status and whether the refusal occurred on open or while fetching a later piece. `replacement=True` means a replacement mapping was available. It does not guarantee that the server accepted it.
- Compare requested mode, selected height, numeric format ID, video codec, transport, separate audio flag and application and yt-dlp versions. An unknown value means the information was unavailable or outside the allowed fields.
- A fallback selection records an attempt. A first-picture entry confirms video reached the display. Its elapsed time starts at page lookup. In the failure line, `load_ms` measures time since loading the selected stream and `first_frame_ms=none` means the tile had not reported a picture.
- The copied report keeps `refused_track` and `refused_status` for the initial refusal and `failed_track` and `failed_status` for the last observed proxy failure. `kind=no_proxy_error` means the proxy had no recorded failure at cleanup. It cannot establish a decoder fault.

The local MPV tests distinguished a 1080p video 403 before first picture from an audio 404 after first picture. A separate successful test recorded a 1440p VP9 refusal, a switch to 1080p H.264 and a first picture. These controlled results do not identify the cause of the Windows refusal.

## Windows 0.11.2 follow-up

The initial Best attempt and all three automatic retries failed before the first picture. The video server returned HTTP 403 for 1440p format 400 even after renewal, then refused 1080p format 399. Both are AV1. The log identifies video as the failing track but cannot establish why the server rejected those requests or which other formats it would accept.

GridPlayer stopped after the first lower format failed. Best and Auto now try one compatible alternative encoding at the lower height when available, using the existing format list. The one-step resolution limit, explicit quality choices and whole-tile retry count stay unchanged.

The local `av1` MPV scenario reproduced the failure before the change. It uses synthetic metadata for refused formats 400 and 399. With the change, format 137 played at 1080p with separate audio, both seeks worked and the neighboring 1440p tile continued. The affected tile needed one lookup and one renewal. On Windows, check whether the reported video offers another encoding and whether it reaches first picture. The original 1440p refusal remains open.

## Windows 0.11.3 dual playback

The Windows session recorded ten video failures and one audio failure across two tiles. On tile 2, Best repeated formats 399 and 299 at 1080p and 398 and 136 at 720p. Lookup 8 displayed a picture at 1080p after 5.278 seconds, then reported a 403 opening separate audio even after renewal. The log cannot establish a concurrency restriction, the cause of those refusals or the availability of other formats. SponsorBlock was enabled.

- Best and Auto prioritize one format per eligible alternate codec, then try remaining distinct formats within the existing retry budget. The warning log records the codec count, format count and choice index. The UHD 620 still prefers non-AV1 options.
- During the first 15 seconds of a load, a separate audio 403 can trigger one reload with the same video format and another audio format in the same language. The limit is per lookup. An active seek, a named quality or live playback prevents this change.
- Both local MPV scenarios below played two generated 1440p clips with separate audio and passed forward and backward seeks. The healthy tile resolved once. The sound case switched from a refused audio track to AAC that appeared only on renewal. The test waits for the replacement request and a selected audio track because MPV can show a picture before reporting a sound failure. The rotate case refused two synthetic video formats and played VP9 on the next retry.
- Windows verification remains open. Play each video alone, then together in both orders with Best. Compare the tile, lookup, retry, track, format and first picture lines. Confirm both clocks advance and listen to each tile individually. Check whether the failure follows the video or the order it opens.

### Morphe comparison

Reviewed [Morphe 99002f1](https://github.com/MorpheApp/morphe-patches/tree/99002f12e624a9003d5379faf25a22adb9d04aa1). Its `StreamingDataRequest` associates requests with video IDs and has an ordered client fallback. GridPlayer keeps recovery local to each tile and selects among the formats yt-dlp already returned. It does not inject Android bytecode or copy client identities.

Morphe's `HideAdsPatch` hooks the Android player and its interface. GridPlayer has neither component. Its yt-dlp and Playwright resolvers now exclude media from known Google ad hosts and Googlevideo candidates explicitly identified as `yt_ads`. This filter affects candidate selection only. It cannot remove promotions embedded in the program or distinguish unmarked ads. Like Morphe's separate `SponsorBlockPatch`, the existing SponsorBlock integration can skip community-marked segments according to user settings.

## Windows 0.11.4 single-video investigation

All eight playback attempts in the reported session ended in a video HTTP 403 before first picture. The subsequent signed-out checkup found Node and resolved 61 formats for the Blender sample. The one successful HTTP 206 was 64 KiB of audio-only format 139-drc. The old checkup selected the lowest bitrate file regardless of track type. It did not test any video format.

- [x] Sample 1440p, 1080p and separate audio independently in the checkup. Warn when a video sample is unavailable. Verify the case where only audio succeeds.
- [ ] Compare the same resolved video format on the affected machine with the same headers and byte range, directly and through the playback proxy. A different test video or a fresh resolution cannot isolate the proxy. Avoid logging signed URLs, headers or cookie values.

### Three-video restart on Windows 0.11.4

The earlier session's second lookup failed on formats 400, 399 and 299. The user's tile report for lookup 3 shows 1440p format 400 playing alongside 2160p format 401. The log does not show what changed between those lookups. Lookup numbers restart with the process.

After restart the first tile failed at 08:59:03, before extraction for the second began at 08:59:09. The Blender sample was added third and opened at 3840 × 2160, 60 fps with D3D11VA while both other tiles retried. Each failing tile exhausted two rounds of one initial attempt and three retries. All 16 failures were video HTTP 403 before first picture. Across those attempts, the proxy recorded 72 upstream refusals including 16 renewed requests and returned 56 refusals to MPV.

This identifies an intermittent failure opening media after extraction. Neither simultaneous startup nor application restart is necessary to trigger the failure. The successful control cannot establish why another request was refused.

- [ ] Compare a failing link and the Blender control using the same direct and proxy checks on each. Do not rely on the fixed Blender sample alone. Record the track, format, range, status, byte count and timing without recording credentials or signed URLs.
- [ ] Compare first failure with the next successful lookup for the same format. Measure duplicate requests before considering changes to retry timing or limiting parallel startup.

### Matched requests and session isolation

In 0.11.5, open **Settings → Streaming → yt-dlp**, paste the affected YouTube URL next to **Test a YouTube link** and run the test. Use **Copy report**, then clear the field and run again for Big Buck Bunny. The field is temporary and only the video ID is used. Keep network and cookie settings unchanged between runs.

The checkup resolves the chosen video once. For 1440p, 1080p, 720p and separate audio it samples the first 64 KiB directly and then through a temporary loopback playback proxy. Both requests use the same format URL, range, settings, format headers and initial cookies. Each uses a fresh session. The probe does not renew failed links or launch a player. An HTTP 429 stops further media requests. Times include local setup and are not throughput measurements.

| Result | What it establishes |
| --- | --- |
| Both return 206 and identical samples | The short range works. MPV can request larger pieces or seek to a later offset. Those requests remain untested. |
| Both return 403 | The refusal also happens without GridPlayer's relay. The exact upstream cause remains unknown. |
| Only one succeeds | Investigate session state, timing and request order. Direct runs first, so one differing pair cannot establish causality. |
| Audio works while video fails | Investigate the selected video format separately. |

A local origin confirmed identical headers, cookies, signed query and range on both paths. A separate test reproduced a shared-session failure. A response cookie set by one tile reached the next when both used the same service and request settings. The fixture rejected the extra cookie with 403. Pooling by YouTube lookup now keeps that state separate while allowing the same lookup's audio and video to share a session. Both two-tile MPV recovery scenarios passed. No evidence shows the real site set such a cookie. This mechanism cannot account for the first failure after restart.

The 72 recorded refusals break down into 32 format opens on tile 1, 24 on tile 2 and 16 retries with renewed sources. The log cannot prove which signed URLs were identical. A new lookup previously recovered format 400. Keep playback retry limits unchanged pending matched Windows results. No preflight requests were added to normal playback.

## Test matrix

| Test | Required evidence |
| --- | --- |
| Two clean streams | Both decoded tracks measure 2560×1440, both clocks advance and both have audio. |
| One expired video URL | One extra lookup for the affected source, fresh request headers, same height, no neighbor reload. |
| High format still denied | A second 1440p encoding opens before any 1080p request. No byte splicing across encodings. |
| No playable 1440p option | Best or Auto can step down once. Fixed 1440p reports a refusal. |
| Sound refused | Temporary failure recovers sound. Persistent failure identifies audio without reducing video height. |
| Seek and cancellation | Seek forward and backward while the neighbor advances. Close during renewal and check that no stale callback reopens the tile. |

## Windows 11 validation

**Desktop observation (Ryzen 9950X3D, RTX 5070 Ti)** — The user reported successful 1080p YouTube playback followed by a 1440p failure. The earlier screenshot showed HTTP 403 on the second tile. A same-video comparison and playback order remain unverified. First open the failed video alone at 1440p. If it fails, compare that same video alone at 1080p. If it plays, add the original 1080p video second. Keep decoder settings unchanged. The T490 result is still pending.

Use the same portable build, player, network and two videos for each comparison. Test the T490 with UHD 620 and the desktop with RTX 5070 Ti separately. Start with MPV hardware decoding and repeat failures with VLC. No developer tools are needed for this pass.

1. Open each video alone. Select 1440p and verify **Playback Statistics** shows 2560×1440. If either source lacks that size, record it and use a known 1440p pair for the hardware test.
2. Open A then B, then B then A in a fresh grid. Repeat with the saved two-tile playlist. Check both actual video sizes after playback stabilizes. Test Best separately when checking automatic recovery.
3. For each order, play for five minutes. Seek one tile forward twice and back once. Confirm the other clock continues, then check each tile's audio individually. Record stalls, dropped frames, decoder, CPU and GPU Video Decode activity.
4. Save **Playback Statistics → Copy report** for both tiles on failure and after recovery. Record the build, order, quality setting and elapsed time. Compare the failed video alone at 1080p. A failure that follows one video points toward its formats or availability. A failure that follows the second slot warrants a concurrency trace. A 403 alone cannot establish a GPU limit.

## Reproduce the local tests

Run the [dual-stream scenario](../../tests/real_app/dual_1440p.py) from the repository root in a development environment with MPV and FFmpeg including libvpx-vp9, libx264 and AAC. These shell commands use separate output directories. Each run produces an app log, a JSON report and generated media.

```sh
GP_TEST_1440P=sound uv run python -m tests.real_app.run tests/real_app/dual_1440p.py --out build/dual-sound
GP_TEST_1440P=rotate uv run python -m tests.real_app.run tests/real_app/dual_1440p.py --out build/dual-rotate
GP_TEST_1440P=clean uv run python -m tests.real_app.run tests/real_app/dual_1440p.py --out build/dual-clean
GP_TEST_1440P=renew uv run python -m tests.real_app.run tests/real_app/dual_1440p.py --out build/dual-renew
GP_TEST_1440P=alternate uv run python -m tests.real_app.run tests/real_app/dual_1440p.py --out build/dual-alternate
GP_TEST_1440P=av1 uv run python -m tests.real_app.run tests/real_app/dual_1440p.py --out build/dual-av1
GP_TEST_1440P=downgrade uv run python -m tests.real_app.run tests/real_app/dual_1440p.py --out build/dual-downgrade
GP_TEST_1440P=retries uv run python -m tests.real_app.run tests/real_app/dual_1440p.py --out build/dual-retries
GP_TEST_1440P=cancel uv run python -m tests.real_app.run tests/real_app/dual_1440p.py --out build/dual-cancel
```

The scenario supplies synthetic yt-dlp metadata and two distinct local source addresses using the same 20-second VP9 test pattern at 24 fps with separate AAC audio. It exercises GridPlayer's format selection, proxy, header renewal and software MPV. Only the retries and rotate cases enable the default whole-tile retries. The clean, renewal and alternate runs check track dimensions, audio selection, both playback clocks and forward and backward seeks. This measures neither physical audio output nor sustained GPU capacity.

### Local results after same-height recovery

| Case | Result | Evidence |
| --- | --- | --- |
| Clean | Pass | Both tracks measured 2560×1440 with one lookup each. |
| Renew | Pass | The right tile received one 403 and retried with a fresh URL and matching header. Both tracks stayed at 2560×1440. The left tile required no additional lookup. |
| Alternate | Pass | After two VP9 refusals, the player opened H.264 with the renewed headers. Both tiles measured 2560×1440. The server received no 1080p requests. The copied report identified both formats. |
| Downgrade | Pass | After two video refusals, Best picked the preferred 1920×1080 file and skipped the unavailable alternative. The neighboring tile stayed at 2560×1440. Both had audio and the recovered tile sought forward and back. |
| Retries | Pass | With persistent refusal, the initial attempt and three retries each made one fresh lookup and one renewal. All eight URLs were requested once. The final error retained HTTP 403 and the neighbor continued. |
| Cancel | Pass | Closing the second tile during renewal left the first playing. The late result did not reopen the closed tile. |

**Local verification** — 2,369 focused tests passed and one macOS Keychain check was skipped. Separate real-app checks covered audio refusal, terminal errors, range renewal and MPV audio synchronization. The generated H.264 alternative tests selection only. A particular YouTube video may offer different encodings or only one at the requested height.

## Desktop incident analysis against 0.9.0

The Windows log contains seven MPV loading failures (−13) across two processes. In the second process four failures occurred at 14:26:08.990, 14:26:14.846, 14:26:23.635 and 14:26:32.253. Each followed a yt-dlp format warning by 75–172 ms. The screenshot supplies the server status. Its expiry text is generic. The timing fits an initial open and three network retries, though the log lacks per-tile identifiers.

In a separate controlled run of tag `v0.9.0-windows` with a local server, refusing the primary video produced “Access denied”, HTTP 403 and MPV −13. Refusing only the separate audio produced “Can't play the sound” without −13. This makes a refused primary media request the stronger explanation. The Windows evidence cannot identify the codec, exact URL, reason for refusal or availability of alternatives.

With default retries and simulated 3.1-second lookups, the failed tile made six lookups and eight video requests. The ten-second renewal cache returned an already refused URL after newer lookups. No alternate encoding was requested. This demonstrates a recovery defect independently of the cause of the first 403. The regression tests above cover these failure modes.
