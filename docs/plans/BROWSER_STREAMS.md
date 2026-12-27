# GridPlayer browser streams and Windows performance

The fork keeps GridPlayer's existing URL resolution, streaming proxy and playback architecture. Browser support is optional. This plan tracks implementation and local verification separately from the two Windows hardware checks.

## Current status

**[Download GridPlayer 0.9.0 for Windows x64](https://github.com/AlexStapleton/gridplayer/releases/download/v0.9.0-windows/GridPlayer-0.9.0-win64-browser-portable.zip)**. This release adds [live stream recovery](#phase-4-recovery-tests) and per-tile diagnostics alongside [performance profiles](#performance-profiles), the [portable benchmark](#run-the-portable-benchmark) and the YouTube seek fix. Hardware calibration and the original stream retests remain open.

### Phase 4 recovery tests

GridPlayer 0.9.0 includes these changes. Tests used generated local media with software decoding on Linux. The Windows hardware runs and the two original YouTube links remain open.

| Test | MPV | VLC |
| --- | --- | --- |
| [Frozen live playlist](../../tests/real_app/live_stall.py), 5 s test timeout | Moving again after about 14 s, one retry | Moving again after about 10 s, one retry |
| [Two concurrent expirations](../../tests/real_app/browser_recovery.py) on two feeds, playlist proxy | 5.6 s then 6.1 s | 6.7 s then 7.0 s |
| [Same expirations via Streamlink](../../tests/real_app/browser_recovery_streamlink.py) | 18.6 s then 16.1 s | 16.8 s then 17.1 s |
| [Timestamp reset](../../tests/real_app/live_discontinuity.py) on Direct, playlist proxy and Streamlink | All three advanced with audio tracks | All three advanced with audio tracks |
| [Video replaced by GIF data after startup](../../tests/real_app/browser_segments.py) | Both HLS paths stopped with a format error | Both HLS paths stopped with a format error |

The freeze test includes time to play through the existing buffer. Both players kept the neighboring tile running. The expiry tests separated the two rounds by 12 seconds after recovery. The proxy shares a lookup during its ten-second cooldown. A late renewal cannot overwrite a newer mapping. MPV also passed the [refused seek](../../tests/real_app/seek_renewal.py) and [separate audio synchronization](../../tests/real_app/scenarios/mpv_streams.py) checks. The latter checks player-reported timing within 100 ms, without physical audio output.

In the [50-cycle test](../../tests/real_app/browser_churn.py), both players opened, reloaded and closed a browser tile while the other video advanced. After each close only the player process remained. MPV private memory rose from 257.9 MiB at cycle 10 to 310.7 MiB at cycle 50. VLC rose from 196.5 to 346.8 MiB on the repeat. These immediate readings warrant a longer test with idle checkpoints. They do not establish the cause.

An initial VLC run logged a fallback and two extra page requests in one cycle. The recent-file code now uses full keys so it cannot redirect simultaneous settings reads by changing the shared group. A regression test reproduces that race independently. The repeat passed every cycle, but the original fallback cause remains uncertain.

**Performance** shows the state and retry count in exported reports. With pressure reduction enabled, repeated overload shortly after an upgrade extends the next recovery wait from 30 to 60 and then 120 seconds. Stable playback restores the original wait. Manual quality selections stay fixed. The network timeout and retry defaults are unchanged.

### Phase 2 playback comparison

Open **Browser Feed** to see available resolutions and audio tracks when the page exposes them. **Possible preview** is an estimate based on the path or a short, finished clip. Auto respects the preferred format, favors live feeds and tries up to three distinct candidates before the first picture. A manual choice stays fixed even if playback fails.

In the [feed selection test](../../tests/real_app/browser_alternates.py), MPV and VLC showed 180p and 360p plus English and Spanish audio before selection. Both rejected a feed containing GIF data. Auto opened the next playable feed. Manually choosing the bad feed produced an error.

The [HLS comparison](../../tests/real_app/browser_segments.py) used the same local live stream with a 150 ms segment delay and deliberately mislabeled MPEG-TS. The Streamlink reader reports a generic type. Each player detected one audio track and recorded zero buffering events during the five seconds after playback started.

| Linux software player | HLS path | Reported type | Detected format | Time to first picture |
| --- | --- | --- | --- | --- |
| MPV | Playlist proxy | image/gif | MPEG-TS | 3.914 s |
| MPV | Streamlink | video/unknown | MPEG-TS | 3.992 s |
| VLC | Playlist proxy | image/gif | MPEG-TS | 4.150 s |
| VLC | Streamlink | video/unknown | MPEG-TS | 3.695 s |

These short runs checked startup and track detection. Audible output, sustained playback and Windows GPU performance require separate checks.

### YouTube seek retest

1. Extract the latest portable ZIP into a separate folder and leave the JavaScript runtime setting on Auto. YouTube uses yt-dlp by default. No Playwright host rule is needed.
2. Start the two videos together. Scrub one forward twice and then backward. Check the audio track and confirm that both tiles continue moving.
3. If playback stalls, copy Playback Statistics for the affected tile, note the seek target and elapsed wait, and record which player was active. Reproduce with Settings → Logging set to Debug if possible. Redact signed URLs, identifiers, cookies and headers before sharing logs.

The Windows report contained three missing-runtime warnings followed by a media-server 403. The log did not identify the failed range or tile. A controlled [two-tile MPV test](../../tests/real_app/seek_renewal.py) used local media with separate audio and video. A 403 during a seek triggered one renewal. Playback advanced beyond 200, 250 and 40 seconds, and the second video continued. A separate native test checked audio synchronization. These tests do not establish the cause of every YouTube refusal.

### Test on Windows 11

1. Extract the new portable ZIP into a fresh folder. Open GridPlayer.exe with Edge installed. The portable app needs no uv or Python installation.
2. Open an authorized page. Right-click the tile and choose **Retry With → Playwright** for a single attempt. To save a rule, use **Always try Playwright first for** and check the host shown. Remove that rule under Settings → Link Resolution when done.
3. On a failed or playing tile, open **Playback Statistics → Copy report**. Record the ZIP name, player and whether **Use Streamlink for HLS streams when possible** was on. Repeat with that switch changed. Leave the decoder setting unchanged.
4. Share the JSON report. It omits page addresses, raw errors, headers, cookies and environment variables. Full debug logs may include private information.

Build numbers here describe project milestones. The first Windows package reports version `0.7.0`. The baseline is [commit c0865e4e](https://github.com/AlexStapleton/gridplayer/commit/c0865e4e4db936dd406b44d6cfa5d6f37591e525) on `windows-browser-test`. The changes have not been merged into `master`.

## Phase progress

The [roadmap](../ROADMAP.md#browser-streams-and-windows-performance) tracks the detailed checklist for each area. The [original phase table](https://github.com/AlexStapleton/gridplayer/blob/c0865e4e4db936dd406b44d6cfa5d6f37591e525/docs/plans/BROWSER_STREAMS.md#progress) used five phases. Build numbers track packages and can span several phases.

| Phase | Available now | Remaining work |
| --- | --- | --- |
| Phase 1 · Browser discovery | Opt-in Playwright, isolated sessions and handoff to the existing resolvers and players | Confirm each authorized source with a real feed |
| Phase 2 · Selection and diagnostics | Browser Feed ranking, preview hints, track details, Auto fallback, Retry With and sanitized reports | Complete. See the [playback comparison](#phase-2-playback-comparison). |
| Phase 3 · Hardware tuning | [Profiles](#performance-profiles), decoder and resource readings, report export and [two grid benchmarks](#windows-11-validation) | Measure UHD 620 and RTX 5070 Ti decoding, dropped frames and resource use at 1, 4, 9 and 16 tiles for Build 4 |
| Phase 4 · Live recovery and resource management | Shared renewal, cancellation, optional quality reduction and incompatible segment detection | [Recovery checks](#phase-4-recovery-tests), memory investigation and Windows endurance tests |
| Phase 5 · Windows distribution | Portable x64 workflow with packaged Edge discovery, VLC and MPV checks | Retest on Windows 11 and validate the installer in Build 5 |

## Progress log

Use this file as the shared tracker. After each change or test, update **Current status**, check off verified work in the milestone checklist and add a row below. Include the date, evidence, decision and next action. Keep unresolved findings open until a repeat test confirms the fix.

| Date | Milestone | Evidence and decision | Next action |
| --- | --- | --- | --- |
| 2026-12-27 | Build 1 · Windows package | [Run 52052369997](https://github.com/AlexStapleton/gridplayer/actions/runs/52052369997) passed the driver and native playback checks. Keep `c0865e4e` as the baseline. | Check browser discovery on the T490. |
| 2026-12-27 | Build 1 · T490 test | The corrected rule enabled discovery. Live playback stalled on one path and showed GIF static on the other. Keep decoder settings unchanged during diagnosis. | Compare the two HLS paths with controlled media. |
| 2026-12-27 | Build 2 · Planning | Six tasks defined, none started. The source of the unexpected image data remains open. | Start with the first item in [the Build 2 checklist](#build-2--completed-work) when implementation is approved. |
| 2026-12-27 | Build 2 · Local playback | [Controlled scenario](../../tests/real_app/browser_segments.py) passed on Linux with VLC and MPV software decoding. Both live transports rejected GIF and played delayed MPEG-TS labeled image/gif. Silent fMP4 VOD played through the playlist proxy. | Verify the Windows ZIP and repeat on the T490. |
| 2026-12-27 | Build 2 · Regression checks | 1,961 focused tests passed on Linux. Only macOS Keychain was skipped. Another 201 passed in a separate environment without Playwright. Both players switched between HLS and DASH, reloaded the selected feed and played direct MP4. | Retain optional browser support. |
| 2026-12-27 | Build 2 · Recovery | The initial build delayed VLC recovery to 54.4 seconds after manifest expiry. [8f60fd88](https://github.com/AlexStapleton/gridplayer/commit/8f60fd886cf773b7c871594940b9ad585c9d87a7) restored the live end-of-stream signal for an empty reader. Streamlink recovery passed at 25.4 seconds on VLC and 18.6 on MPV. The playlist proxy recovered in 11.5 and 8.1 seconds respectively. | Use the package containing the fix. |
| 2026-12-27 | Build 2 · Windows ZIP | [Run 52070168398, attempt 2](https://github.com/AlexStapleton/gridplayer/actions/runs/52070168398/attempts/2) passed the driver, native playback and packaged Edge discovery checks for `8f60fd88`. The first attempt could not acquire a runner. | Test the ZIP on both Windows 11 machines. |
| 2026-12-27 | Build 2 · YouTube seek fix | [5bb817ef](https://github.com/AlexStapleton/gridplayer/commit/5bb817ef) resumes interrupted range requests with updated headers. [c02be587](https://github.com/AlexStapleton/gridplayer/commit/c02be587) lets yt-dlp find the bundled Node runtime. 692 focused tests passed. | Retest the two original videos on Windows. |
| 2026-12-27 | Phase 2 complete | 1,919 regression tests passed with one macOS-only skip. MPV and VLC passed the feed selection and HLS checks. [Windows run 52074633989](https://github.com/AlexStapleton/gridplayer/actions/runs/52074633989) packaged `cf2067e1` with the seek fix. | Retest both videos and measure hardware decoding on Windows 11. |
| 2026-12-27 | Phase 3 · Local verification | 1,098 focused tests passed. The [real-app scenario](../../tests/real_app/performance.py) ran all four stages with software MPV and VLC, exported reports and checked cleanup after completion and cancellation. A local Playwright HLS run with Efficiency selected 720p in a 1080-pixel tile and recorded zero browser processes during playback. | Collect native Windows 11 measurements before changing defaults. |
| 2026-12-27 | 0.8.0 Windows x64 | [Tagged source](https://github.com/AlexStapleton/gridplayer/tree/v0.8.0-windows) passed 1,259 focused tests on Linux. The [Windows build](https://github.com/AlexStapleton/gridplayer/actions/runs/52152781440) passed packaged player, performance counter, Node and Edge checks. The initial publishing step failed. The [successful retry](https://github.com/AlexStapleton/gridplayer/actions/runs/52153470308) preserved the ZIP and verified its SHA-256 before publishing. | Run the [portable benchmark](#run-the-portable-benchmark) on both Windows 11 machines. |
| 2026-12-27 | Phase 4 · Local checks | 1,282 focused tests passed with one platform skip. Both players passed the frozen playlist, repeated expiry and timestamp reset tests. | Investigate memory growth and run Windows endurance tests. |
| 2026-12-27 | 0.9.0 Windows x64 | [Tagged source](https://github.com/AlexStapleton/gridplayer/tree/v0.9.0-windows) · [Windows package checks and publication](https://github.com/AlexStapleton/gridplayer/actions/runs/52178768623) · [Release and checksum](https://github.com/AlexStapleton/gridplayer/releases/tag/v0.9.0-windows) | Verify live recovery and memory usage on both Windows 11 machines. |

## Build 1 — implemented and tested

| Area | Implemented | Evidence and limits |
| --- | --- | --- |
| Discovery | Optional Playwright rules, isolated browser contexts, cancellation and one concurrent browser | The T490 discovered one HLS candidate. A preferred format alone does not enable discovery. |
| Native playback | Existing Streamlink, yt-dlp and Direct resolvers, `ResolvedVideo`, proxy and MPV/VLC | Local HLS, DASH and MP4 scenarios passed on both software players. Compatibility with the reported live source remains unresolved. |
| Selection and diagnostics | Browser Feed, format preference, loading status and Playback Statistics | Feed switching, reload and frame counters passed locally. A failed load can still obscure the original resolver error. |
| Resource management | Tile-sized Auto selection, per-machine ceiling and optional pressure control | Simulated pressure drove real quality changes. Neither Windows machine has a measured performance profile. |
| Live recovery | Shared renewal, refreshed headers, cancellation and retry handling | Forced expiry and repeated teardown passed locally. Startup can still stall for two minutes. |
| Distribution | Portable Windows x64 ZIP with Playwright driver, MPV and VLC, using installed Edge by default | [GitHub Actions run 52052369997](https://github.com/AlexStapleton/gridplayer/actions/runs/52052369997) checked the driver version, played the bundled clip with both players and uploaded the ZIP. The T490 ran the portable build. Installer validation remains open. |

## T490 incident — what the logs establish

| Attempt | Observed result | Implication |
| --- | --- | --- |
| Before the rule was corrected | The saved host rule selected Streamlink. Eight attempts tried yt-dlp and Direct without invoking Playwright. | Choosing Playwright for the host enabled discovery. There is no confirmed settings persistence bug. |
| Streamlink live reader enabled | Playwright found one candidate. The playlist and segment requests returned HTTP 200. MPV stayed in Opening for about 120 seconds before retrying. | A successful HTTP response alone cannot establish that a segment is playable. |
| Streamlink live reader disabled | The playlist proxy delivered responses marked `image/gif`. MPV selected GIF at 512 × 8277, logged invalid image heights, exposed no audio track and buffered repeatedly. The tile showed static. | MPV decoded image data. The logs do not show whether the responses also contain usable standard video. |

**Open questions** include whether the browser plays the same page with sound, whether the proxy changes any relevant bytes or metadata, and whether this source requires browser-specific processing. The logs do not implicate the UHD 620. Keep the current decoder settings during diagnosis. Do not assume that changing a MIME type or file extension will fix playback.

## Build 2 — completed work

- [x] **Reproduce both paths.** Use generated local HLS fixtures with valid MPEG-TS and fragmented MP4, mislabeled standard video, GIF data, HTML, corrupt segments and delayed responses. Compare the upstream response, the proxy output and the decoder selected by MPV or VLC. Record content type, size, format and timing without retaining private URLs or payloads.
- [x] **Validate media in the existing proxy.** Inspect a bounded sample without consuming bytes needed by the player or duplicating downloads. Distinguish playlists, initialization segments, video, audio and unexpected images. Only correct metadata when the underlying format is verified. Preserve normal GIF viewing, audio-only playback and valid streams without audio.
- [x] **Explain failures and bound retries.** Show the failed stage and preserve the first meaningful cause through fallback. Stop retrying a confirmed incompatible candidate. For transient failures, retain cancellation and recovery. Test slow valid streams before changing defaults.
- [x] **Extend Playback Statistics.** Make diagnostics accessible on failed tiles. Include resolver order, candidate count, transport, response type, detected format, decoder, tracks, buffer and retry reason. Add copy/save with redaction tests for signed URLs, headers, cookies, tokens and environment data.
- [x] **Simplify resolver choice.** Add per-tile retry with Playwright, Streamlink, yt-dlp or Direct, plus an explicit option to remember a trusted host. Show which rule matched. Evaluate a Playwright priority choice and trusted-source fallback while keeping browser use opt-in.
- [x] **Verify the portable build.** Add a packaged discovery test against a local JavaScript page in addition to the existing driver and playback checks. Give each ZIP a distinct build identifier. Test with browser support disabled as well.

### Build 2 findings and limits

- Before validation both proxy routes forwarded test GIF data with HTTP 200. The proxy now inspects up to 512 bytes from the existing first read. It returns 415 for recognized image, HTML or nested playlist signatures. A manual reload starts fresh. It never searches inside an image for hidden media.
- The playlist proxy checks each media response beginning at offset zero and skips keys and initialization maps. Streamlink exposes a combined byte stream, so only its opening bytes are checked. Its response type is synthetic and the upstream size is unavailable. Initial read time includes opening the stream. Later changes inside a combined stream remain an open limitation.
- The controlled test injected a 150 ms segment delay. It verified moving pictures and the report on each player. HTML, audio signatures and unknown bytes have unit coverage. Unknown bytes pass through to native playback. No global timeout or decoder changes were needed.
- One-time retries bypass priority rules for the request. Renewal keeps that resolver. Saved host rules use the existing priority list. Keep Playwright out of global defaults to avoid launching a browser on unrelated links. The rule number in the report uses the first row as 1.
- The package workflow runs the standard self-check and then a second check with JavaScript discovery enabled. Each ZIP includes the run ID, attempt and short commit ID.

### Build 2 acceptance criteria

1. Valid local HLS plays with both players through both HLS paths. Existing DASH, MP4, local files, playlists and browser-free behavior continue to pass.
2. A confirmed image or HTML response in a video segment produces a specific error without prolonged static or repeated requests for the same incompatible media. Unknown formats are reported honestly.
3. A user can see which resolver ran, why fallback happened and what the player received, then export a sanitized report. A one-time retry leaves saved rules unchanged.
4. Closing a tile cancels pending work. Other tiles continue playing. Repeat the T490 test with an authorized source and record whether playback succeeds or a clear compatibility error appears.

Provisional timing experiments use 10 seconds for browser launch, 15 for discovery, 5 for validation, 15 for first frame and 10 for a stall. Compare up to three transient retries after 2, 5 and 10 seconds against the existing behavior. These are test values only.

## Later milestones

| Milestone | Planned work | Completion check |
| --- | --- | --- |
| Build 3 — live reliability | Compare native HLS where supported. Test expiry, discontinuities and audio synchronization during longer sessions. | Verify recovery with other tiles playing and preserve explicit selections. |
| Build 4 — hardware profiles | Benchmark both Windows 11 machines. Tune Auto ceilings, pressure thresholds and browser concurrency from measurements. Keep one browser by default until data supports changing it. | Record actual hardware decoding, CPU, GPU Video Decode, memory, frame loss, stalls and startup time at 1, 4, 9 and 16 tiles. |
| Build 5 — stability and distribution | Run longer lifecycle and recovery tests, refine the settings and diagnostics UI, and verify portable and installer packages with and without Playwright. | Document measured limits, regressions, remaining compatibility gaps and a repeatable Windows release checklist. |

Keep discovery limited to authorized media. Preserve the existing architecture, browser isolation and normal resolver defaults. No persistent browser rendering, DRM handling or access-control bypass is planned.

## Build 1 implementation details

1. **Discovery.** Only a matching Playwright rule can launch a browser. YouTube retains its existing handling. One browser runs at a time per app process. Each lookup uses a fresh context with no saved login. Launch and observation each have a 12-second timeout. Observe successful media responses for another 600 ms after the first candidate, within the observation deadline. Keep up to 16 candidates and try up to three automatically. Close Chromium before handing off to the player.
2. **Handoff.** HLS goes to Streamlink with yt-dlp as a fallback, DASH to yt-dlp and MP4/WebM to Direct through the proxy. Preserve the original page and return a `ResolvedVideo`. Only the media request's user agent, referrer and origin carry over from the browser. No DRM handling or interactive login. Ordinary resolver order remains available when automatic discovery fails.
3. **Selection.** Browser Feed applies to the current tile and page. A key derived from media type, scheme, host and path survives rotating query signatures and reordered responses. Query-only variants collapse into one choice. Changing a host or path can invalidate a selection. An unavailable explicit selection reports an error. Choosing Auto clears it. The choice and discovered URLs stay out of the saved playlist.
4. **Diagnostics.** Playback Statistics reads available counters asynchronously. MPV reports the hardware decoder, dropped frames and cached seconds. VLC reports lost pictures. The panel labels missing values as unavailable. The existing decoder and output settings remain in charge of hardware acceleration.
5. **Auto quality.** Fit the available sizes to physical tile height, respecting the local maximum when possible. If every rendition is too large, use the smallest. The optional pressure control samples every two seconds. Three consecutive samples with buffering or at least four lost frames per interval lower the limit by one size. Fifteen quiet samples restore one step. Manual quality, Best and audio-only bypass it. Both the ceiling and pressure control default to off.

## Build 1 live recovery results

Two live HLS manifests expired together while a local video played in a third tile. Each page was discovered once initially and once again after expiry. Both live pictures moved again, the local video advanced and closing a fourth tile disconnected a stalled browser request. Times below are individual Linux software playback runs from forced expiry to observed motion on both tiles. They include buffered playback and local browser startup.

| HLS delivery | VLC | MPV | How playback recovered |
| --- | --- | --- | --- |
| GridPlayer playlist proxy | 7.8 s | 6.2 s | The proxy refreshed the original pages and retried the refused playlists. |
| Streamlink live reader (default) | 18.2 s | 16.5 s | Streamlink stopped reading the expired links and GridPlayer retried the tiles. |

During a second run alongside the unit suite, recovery took 16.9 seconds on VLC and 16.1 on MPV through the proxy, and 25.4 and 23.7 seconds respectively through Streamlink. The differences illustrate how much system load can affect recovery.

Run the [proxy scenario](../../tests/real_app/browser_recovery.py) or [Streamlink scenario](../../tests/real_app/browser_recovery_streamlink.py) with the same real-app command below, using a separate output directory for each. These tests use generated local media. The Streamlink scenario permits one network retry. The separate `stream_stalls` scenario passed on VLC for permanent refusal, interrupted playback and a hanging request.

Proxy renewal now separates requests with different page headers and uses the fresh session for retries and subsequent fragments. Matching concurrent requests share one lookup. The renewal cache discards expired results and their locks on subsequent lookups. Closing a tile cancels queued discovery or a pending page navigation.

## Lifecycle and quality checks

- Five open, reload and close cycles per player produced ten page requests each. No live Chromium or Playwright driver child remained at any checkpoint. Another tile stayed open.
- Private memory in MiB after each close was 228.9, 229.7, 240.1, 237.7 and 247.3 for VLC, and 221.9, 234.6, 228.9, 222.6 and 222.6 for MPV. A repeat under concurrent test load returned to one process after every close, with VLC spanning 184.2–196.7 MiB and MPV 162.6–185.7 MiB. Short runs cannot establish long-term stability. Rerun `browser_churn.py` with `GP_CHURN_CYCLES=50` for a soak test.
- Both players kept the statistics panel open across a video-to-picture switch and marked the missing decoder as unavailable. Both opened HLS, switched to DASH, kept the selected feed across reload, returned to Auto, displayed frame counters and played MP4. Four simultaneous local HLS tiles played after browser teardown on both software drivers.
- With a 180p ceiling and pressure control disabled, the timer stayed off. With pressure control enabled, simulated drop readings drove real playback to 90p and back to 180p. A manual 360p choice stopped polling. These checks test the policy. They do not measure GPU capacity.
- A separate environment without Playwright passed 80 tests covering browser resolution, URL workers, cleanup, playback counters and quality adaptation. Unit coverage includes a failed Edge launch followed by a successful retry with an explicit executable.

## Windows 11 validation

These are starting settings for testing. Neither machine has been benchmarked yet.

| Machine | Decoder | Stream quality | Initial ceiling |
| --- | --- | --- | --- |
| Lenovo T490, i7-8665U, UHD 620, 48 GB | MPV Hardware, CPU fallback Auto | Auto | 720p, then compare 480p |
| Ryzen 9950X3D, RTX 5070 Ti | MPV Hardware, CPU fallback Auto | Auto | No limit, then compare 1080p |

The synthetic HLS generator produces 25 fps H.264 at 360p, 480p, 720p and 1080p. MPV software and multiprocess VLC software both selected 720p for a 1080-pixel tile under a 720p ceiling on Linux. The same commands below exercise the Windows hardware paths.

### Performance profiles

Choose **Settings → Advanced → Performance**. The existing decoder, MPV CPU fallback, buffering settings and browser concurrency stay under their current controls. MPV already checks hardware availability, limits software decoder threads and scales according to the drawing area. This phase keeps those defaults pending measurements.

| Profile | Behavior |
| --- | --- |
| Custom (default) | Fit Auto streams to the physical tile height. Preserve the existing maximum height and optional pressure backoff. |
| Automatic | Select Balanced on an active UHD 620 display adapter, Maximum Quality on RTX 5070 Ti and Custom elsewhere. Adapter identification cannot confirm the active decoder. |
| Efficiency | Cap Auto at 720p. Use Fast scaling if MPV picture quality is Auto. |
| Balanced | Cap Auto at 1080p. |
| Maximum Quality | Target 1.5 times the physical tile height, with no extra increase past 2160p. |

The lowest active ceiling wins, subject to available renditions. A source with only one size cannot be scaled down at the server. Best and manual choices keep their existing behavior. On UHD 620, non-Custom profiles avoid an AV1 Auto selection when the ladder offers a known H.264, HEVC or VP9 option at the same or lower resolution within the ceiling. The existing resize delay applies. Single-entry live manifests take their target when opened.

### Run the portable benchmark

1. In the Phase 3 app, choose MPV Hardware under **Settings → Advanced → Video Decoder**. Keep the same window size, display scaling, power mode and local clip for each comparison.
2. With a fresh empty grid and no saved playlist open, right-click and choose **Performance → Run performance benchmark**. Select a local video, ideally a representative 1080p H.264 clip at least 90 seconds long. No development tools are required.
3. Keep the window visible. GridPlayer adds muted looping copies to reach 1, 4, 9 and 16 tiles. Each stage waits for every clock to advance and then samples for 15 seconds. Stop or close the dialog to remove temporary tiles. A stalled or failed stage can end the test early.
4. Choose **Export performance report** before closing. Repeat with VLC Hardware, saving a separate JSON file. Reports omit paths, addresses, device identifiers and stream titles. Label files by machine and driver.

The local clip measures decoding and rendering at a fixed source resolution. To test Auto ceilings, open the same multi-resolution streams at each setting and export a live snapshot from **Performance**, or use the scripted HLS test below. A smaller tile cannot change the encoded size of a local file.

The dashboard reports CPU across all logical processors, summed process working sets (which may count shared memory twice), and Windows GPU engine use for the app and child processes. Network receive is system-wide. A dash indicates unavailable data. VLC may omit its active decoder. Check Task Manager's Video Decode graph independently. Each stage summarizes mean resource use and changes in drop and stall counters. Grid readiness includes the time to observe motion. The benchmark checks playback progress and does not measure exact presentation FPS.

The Linux smoke tests used a generated 320 x 180 clip and shortened two-second sampling intervals. They verify the workflow. Frame drops were observed under load, so these results do not establish a smooth 16-tile hardware target.

### Run the grid on Windows

Use a checkout with uv, FFmpeg including libx264, VLC and libmpv available. The [existing Windows build](../../scripts/pyinstaller/build_win.sh) extracts the x64 MPV DLL at the path below. Run the generator once per checkout. It refuses to overwrite an existing directory. The test opens a real window. Keep it visible, use the same power mode and display scaling across runs and check **GPU -> Video Decode** in Task Manager.

```powershell
uv sync --locked --extra browser
uv run --locked --extra browser playwright install chromium
uv run --locked --extra browser python -m tests.real_app.bench.make_browser_hls
$env:GP_LIBMPV_PATH = (Resolve-Path build/libmpv-win64/libmpv-2.dll).Path
$env:REAL_APP_QT_PLATFORM = "windows"
$env:GP_GRID_MEDIA = (Resolve-Path build/bench-media/browser-hls).Path
$env:GP_GRID_HEIGHT = "1080"
$env:GP_GRID_SECONDS = "60"
$caps = 720,480
foreach ($driver in "mpv_hw","vlc_hw_sp") {
    $env:REAL_APP_VIDEO_DRIVER = $driver
    foreach ($cap in $caps) {
        $env:GP_GRID_CAP = "$cap"
        foreach ($n in 1,4,9,16) {
            $env:GP_GRID_CELLS = "$n"
            $out = "build/grid/$env:COMPUTERNAME-$driver-$cap-$n"
            uv run --locked --extra browser --with "psutil>=6,<8" python -m tests.real_app.run tests/real_app/browser_grid.py --out $out
            if ($LASTEXITCODE) { throw "Check $out/report.json and app.log" }
        }
    }
}
```

Use `$caps = 0,1080` on the desktop. This 1080p fixture should give the same selection for either desktop cap. To compare above 1080p use an authorized higher-resolution HLS folder containing `master.m3u8` as `GP_GRID_MEDIA` and a taller window. Repeat a struggling case with `GP_GRID_PRESSURE=1` in a fresh output folder.

Each `grid.json` separates startup time from one-second playback samples, with CPU use in units of one logical core (100% per core), player state, tile pixels, quality, drops, buffering, decoder and retry counts. Each sample also records process-tree memory and normalized CPU, available GPU engine readings and browser counts. The final usage record includes handle counts. Set `GP_GRID_PROFILE` to `automatic`, `efficiency`, `balanced`, `quality` or `custom` (default). A missing metric is unknown. Check for counter resets across reloads. Confirm that hardware decode is active, motion continues, dropped frames stay low and the process tree shuts down. Use the [existing load bench](../../tests/real_app/bench/README.md) for exact frame presentation rates and real footage. Keep machine recommendations provisional until native measurements exist.

### Package checks

Use Windows x64 Python, Git Bash, uv, just, wget, zip, 7-Zip and Inno Setup 6 as in the [Windows build job](../../.github/workflows/build.yml). Build and test each flavor in turn. They share the extracted app directory. Their installer and portable archive names differ.

1. Run `just build-win-package`. Confirm a local file, an existing playlist and ordinary Streamlink, yt-dlp and Direct links work without Playwright. A Playwright rule should fall back cleanly.
2. Run `just build-win-browser`. This uses its own build environment and locked dependencies. It checks for the bundled Playwright driver. The installer and portable filenames contain `win64-browser`. The browser itself comes from installed Edge or `GP_CHROMIUM_PATH`.
3. Try both browser builds against an authorized test page, select a feed, resize a tile, reload and close. Check Task Manager for lingering driver or browser children. Verify ordinary playback again with browser rules removed. Do not install over an existing setup without backing up user data.

### Reproduce the cloud checks

After [browser setup](../../README.md#optional-browser-discovery), run the following from the repository root with the native playback libraries available. Use different output directories for each driver. The scenarios use generated local media and isolated settings.

```bash
for driver in vlc_sw_sp mpv_sw; do
    for scenario in discovery pressure recovery recovery_streamlink churn; do
        REAL_APP_VIDEO_DRIVER="$driver" uv run --locked --extra browser --with 'psutil>=6,<8' \
            python -m tests.real_app.run "tests/real_app/browser_$scenario.py" \
            --out "build/browser-$driver-$scenario" || exit 1
    done
done
```

The standard unit suite uses `uv run --locked --extra browser pytest -q`. The optional live player checks above are separate. Keep all testing local or use sources you have permission to play. Commits, pushes and publication require explicit approval.

## Build 1 cloud verification

The default suite with the browser extra finished in 20 minutes 27 seconds with 11,390 passes, 62 skips, 150 deselected real-app scenarios and no failures. Nine Python multiprocessing fork deprecation warnings came from the process crash tests. A focused run after the last adjustments passed 125 tests, including the additional feed selection and pressure checks. The separate browser-free run passed 80 tests. The select real-app runs are described above.

Ruff lint and formatting, Markdown lint, lock consistency and Git whitespace checks passed. The Python wheel built and its metadata limits Playwright to the browser extra. Both Windows recipes passed dry runs and the build scripts passed syntax checks. The separate Windows CI and T490 results are recorded above. The Linux suite cannot measure either target GPU.

## Download the Windows test ZIP

[Download the 0.9.0 portable ZIP](https://github.com/AlexStapleton/gridplayer/releases/download/v0.9.0-windows/GridPlayer-0.9.0-win64-browser-portable.zip) or [view the release and SHA-256 checksum](https://github.com/AlexStapleton/gridplayer/releases/tag/v0.9.0-windows). Extract the entire folder and start GridPlayer.exe. Keep portable_data in place.

### Build another test ZIP

On the fork, open **Actions → prerelease_github → Run workflow**. Choose
`windows-browser-test` and check **Only build** (`dry_run`). This combination
runs only the Windows browser build. Leave the release controls alone.
Open the successful run and download the artifact ending in
`win64-browser-portable.zip`. Extract the entire folder and launch
`GridPlayer.exe`. Leave the `portable_data` directory in place. Windows 11's
installed Edge handles discovery. The artifact expires after 14 days.
