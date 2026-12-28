# GridPlayer browser streams and Windows performance

The fork keeps GridPlayer's existing URL resolution, streaming proxy and playback architecture. Browser support is optional. This plan tracks implementation and local verification separately from the two Windows hardware checks.

## Current status

**[Download GridPlayer 0.10.1 for Windows x64](https://github.com/AlexStapleton/gridplayer/releases/download/v0.10.1-windows/GridPlayer-0.10.1-win64-browser-portable.zip)**. See the [PR integration tracker](PR_INTEGRATION.md) for playback fixes, measurements and outstanding Windows tests.

**0.10.0 changes** include [reload cleanup](#reload-memory-checks) and [Windows memory counters](#run-the-portable-benchmark). [YouTube startup recovery](YOUTUBE_1440P.md#implementation-order) now isolates renewals by lookup and tries a second encoding at the same height. The original Windows refusal remains unexplained. See the [local test results](YOUTUBE_1440P.md#local-results-after-same-height-recovery).

### Browser discovery investigation

**Open · Browser discovery.** Investigate the Windows 11 RedZone report separately from [reload memory use](#reload-memory-checks). This failure occurred during link resolution, earlier than the previous HLS playback stalls.

**Evidence from 0.9.0** — The log shows 14 attempts ending with yt-dlp reporting an unsupported URL and Direct receiving HTML. Loading a copy of the supplied settings locally selected Playwright → yt-dlp → Direct for the reported page. The saved host rule matched and Streamlink for HLS was off. The log does not establish whether Playwright ran on Windows, whether Edge launched or whether any media was detected.

#### Delayed embedded players after 0.11.0

The Wild–Golden Knights watch page returned HTTP 403 to a cloud request for the page itself. The Windows response, resolver order and presence of playable media remain unknown. A denial before page load is separate from the media server refusing a playlist or segment.

A [local regression scenario](../../tests/real_app/browser_alternates.py) requests a preview and creates an iframe 1.2 seconds later. The original 0.6-second collection window missed the later feed in a controlled resolver test. Version 0.11.1 allows up to three seconds after the first candidate when only a preview named in the URL or a nonpreferred type has appeared. The original overall observation timeout still applies. Both MPV and VLC found the delayed sources, rejected an incompatible feed and played the local live stream. A manual feed choice stayed fixed.

New report categories distinguish browser launch failure, top-level page access denial (401 or 403), other page HTTP errors and no recognized media while child frames were present. Frame presence alone cannot establish that a player loaded. No clicks, sign-ins or additional page requests are automated.

#### Click-to-play investigation

The 0.11.0 Windows report confirms the watch page needs a Play click. The saved host rule selects Playwright first. In the supplied log eight attempts finished with an unsupported URL from yt-dlp and HTML from Direct. That log level could not distinguish browser launch failure from a page waiting for input.

The 0.11.1 **Retry With → Playwright (click Play in browser)** action opens an isolated window for up to 45 seconds of observation. Press Play on the trusted page yourself. Discovery ends once a preferred non-preview feed settles, or on timeout, close or cancellation. A saved rule, a normal retry and proxy renewal stay headless. Each retry uses a fresh context. Downloads are disabled. Browser-only, protected or session-bound playback can still fail. The original site remains unverified.

#### Collect evidence

- [ ] On the same Windows installation, copy **Playback Statistics → Copy report** after a normal failure, then again after **Retry With → Playwright**. Keep the decoder and HLS settings unchanged. Record the build and compare `rule`, `attempts`, `fallback`, `reason`, `candidates` and `transport`. A missing candidate count means unknown.
- [ ] If the normal attempt omits Playwright, check the active portable data folder, rule order and saved settings after restart. The forced attempt should use Playwright alone.
- [ ] If Playwright ran, distinguish missing driver or Edge, launch failure, navigation or observation timeout, no media observed and candidates rejected. Compare a known working local page with an embedded player using the same generated media. Check delayed playback and whether the player requires interaction.
- [ ] If a feed reaches the proxy, record the first playlist or segment failure and follow the [Windows HLS comparison](#test-on-windows-11). Keep this separate from failures before handoff.

#### Diagnostics and regression tests

- [ ] Preserve the first Playwright failure in the tile and copied report when all resolvers fail. Keep the full attempt order and allow successful fallback. At the default log level record a safe failure category, launch status, discovery duration and observed and accepted candidate counts. Exclude URLs, headers, cookies and raw browser errors.
- [ ] Test saved rules and one-time retries with simulated launch failures, timeouts, empty pages, incompatible media and a working embedded stream. Cover fallback success and failure, report redaction and browser cleanup on cancellation.
- [ ] Close the investigation when the Windows evidence identifies the failing stage and a repeat test shows either working playback or a specific, reproducible limitation. Record the result here and keep any unresolved source compatibility issue open.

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

### Reload memory checks

**0.10.0 changes.** Two separate issues affected the measurements.

- The real-app test loop skipped Qt deferred deletion. From cycles 10 to 40 it retained 30 closed video blocks. The runner now delivers deferred deletes and the churn scenario checks that Qt destroys each closed tile. With direct MPV playback, the old runner reached 312.6 MiB at cycle 100. The corrected run reached 192.1 MiB. This comparison measures a test harness change.
- The streaming proxy kept registrations after playback ended. After 20 browser cycles on MPV, the control retained one session, two streams and 40 segment samples. With proxy cleanup alone, all three counts fell to zero. Closing a tile now rejects further requests for that playback, lets current responses finish and closes the HTTP pool when its last user leaves. The tile keeps the last segment summary for diagnostics.

Linux software playback with a neighboring local video. Each cycle opens, reloads and closes a second tile. The browser discovers a local HLS feed. Direct opens the master playlist without Chromium. Private memory is process-tree USS in MiB after one second idle, test-only Python garbage collection and another 300 ms for Qt.

| Playback | Cycles | Cycle 10 | Final cycle | Final handles |
| --- | --- | --- | --- | --- |
| MPV direct | 100 | 171.4 | 192.1 | 16 |
| VLC direct | 50 | 163.2 | 161.9 | 16 |
| MPV browser | 20 | 201.4 | 231.7 | 18 |
| VLC browser | 20 | 195.1 | 263.2 | 18 |

Repeat [browser_churn.py](../../tests/real_app/browser_churn.py) with `GP_CHURN_SOURCE=browser` or `direct`, `REAL_APP_VIDEO_DRIVER=mpv_sw` or `vlc_sw_sp` and `GP_CHURN_CYCLES=100`. Compare immediate, idle and settled readings in `usage.json`. Browser runs require Playwright and Chromium. Allow VLC to reach the loopback server directly.

All four runs kept the neighboring tile moving. Browser children exited and proxy registrations were empty at the browser checkpoints. MPV memory still varied between checkpoints. These runs do not establish a stable long-term ceiling or Windows GPU usage. Repeat both paths on Windows 11 before tuning hardware limits.

#### Extended browser runs

With `GP_CHURN_CYCLES=50` and `GP_CHURN_FINAL_IDLE=15`, each player made 100 page visits. Both ran concurrently on Linux with software decoding. A local video continued playing throughout, including the final 15 seconds without reloads. Each measurement below is process-tree USS in MiB before test-only garbage collection.

| Player | 10 cycles | 20 | 30 | 40 | 50 | 50 after 15 s |
| --- | --- | --- | --- | --- | --- | --- |
| MPV | 236.7 | 239.1 | 269.3 | 256.1 | 267.7 | 260.4 |
| VLC | 197.2 | 210.8 | 219.4 | 232.0 | 235.6 | 270.2 |

Every checkpoint after collection showed zero retained tile wrappers, zero proxy entries and 18 open file descriptors per player. Browser children exited after each close. Final collection left both memory readings unchanged to one decimal place. VLC grew another 34.6 MiB during the final wait. These runs preceded the Streamlink lookup change below.

#### Streamlink retention and memory controls

The neighboring clip alone advanced for 260 seconds on MPV and 265 seconds on VLC. Both ran concurrently. MPV ended near 100 MiB USS and VLC near 95 MiB. A separate 30-cycle VLC run with one-second measurements showed why USS alone is insufficient. During the final wait, USS rose from 199.9 to 208.4 MiB while resident memory stayed at 273.5 MiB. Private file-backed mappings rose from 13.0 to 21.4 MiB. Shared library pages can become private as other processes exit. This explains the later observation. The precise breakdown of the original 34.6 MiB increase is unknown.

The object counts revealed a separate issue in Streamlink 8. Its URL lookup cache can hold up to 128 results, including their sessions. Playwright HLS discovery checked the same URL twice, once to choose a resolver and again to resolve it. The local change delegates directly to the Streamlink resolver and uses its public plugin matcher for matching HTTP and HTTPS links. In 0.10.1, redirects and links requiring normalization still use Streamlink’s standard resolver and cache. Relay sessions skip loading the plugin registry.

An eight-cycle VLC comparison counted live Python objects after collection at cycles 2 and 8. Each cycle opened and reloaded the browser tile, then closed it.

| Change from cycle 2 to 8 | Before | After |
| --- | --- | --- |
| Streamlink sessions | +24 | 0 |
| Streamlink HTTP sessions | +24 | 0 |
| Plugin matcher objects | +5,688 | 0 |
| Player anonymous resident memory | +12.0 MiB | −7.5 MiB |

The earlier eight-cycle runs both retained 12 additional Streamlink cache objects. GridPlayer also keeps up to ten recent closes for reopening.

**0.11.0 investigation.** A loopback HTTP host redirected 50 distinct page paths to one live HLS playlist. Each trial used a fresh resolver, completed resolution and dropped the resolver. After garbage collection, weak references showed the following with Streamlink 8.6.3.

| Version | Surviving lookup sessions | Surviving plugin caches | URL cache entries |
| --- | --- | --- | --- |
| Before (147371a9) | 50 | 50 | 100 |
| 0.11.0 | 0 | 0 | 0 |

Two independent references kept objects alive. Streamlink's class-level URL cache held sessions through redirects, including their request headers. GridPlayer now binds the uncached lookup method to its one-shot sessions when available. Streamlink also registered a save callback for each plugin cache at process exit. GridPlayer unregisters that callback only for a completed built-in HLS lookup with a clean cache. Missing internal attributes leave Streamlink's default behavior intact. The [regression tests](../../tests/test_resolver_streamlink_lookup.py) cover redirect headers, successful and failed HLS lookups, pending writes and custom plugins. Recheck both hooks on Streamlink upgrades.

For the control, set `GP_CHURN_SOURCE=neighbor` and `GP_CHURN_SECONDS` to the length of the comparison in seconds. For the browser run, set `GP_CHURN_FINAL_IDLE=30` to record the final wait once per second. Linux samples include main-process RSS, anonymous, private clean and private dirty memory where available. Run each driver separately for stable memory comparisons.

#### 0.11.0 reload results

Run the four combinations one at a time from the repository root, with the real-app test dependencies installed. Export `REAL_APP_VIDEO_DRIVER` as `mpv_sw` or `vlc_sw_sp` and `GP_CHURN_SOURCE` as `browser` or `direct`. On Linux, allow direct loopback traffic. The MPV browser run overlapped the unit suite, so timing and shared library usage may vary.

```bash
GP_CHURN_CYCLES=50 GP_CHURN_FINAL_IDLE=15 REAL_APP_HANG_S=650 \
  python -m tests.real_app.run tests/real_app/browser_churn.py \
  --out "build/memory11-${REAL_APP_VIDEO_DRIVER}-${GP_CHURN_SOURCE}"
```

Each memory cell shows process-tree USS / player anonymous resident memory in MiB. Cycle 10 and the final reading include test-only garbage collection. The one-second reading at cycle 50 precedes collection. File descriptor counts were constant across all five settled checkpoints per run.

| Playback | Cycle 10 | Cycle 50 after 1 s | Cycle 50 after 15 s and collection | File descriptors |
| --- | --- | --- | --- | --- |
| MPV browser | 272.4 / 211.3 | 293.7 / 232.5 | 274.7 / 213.6 | 19 |
| MPV direct | 189.7 / 128.8 | 216.2 / 155.3 | 217.7 / 156.7 | 17 |
| VLC browser | 243.1 / 179.3 | 256.8 / 193.0 | 247.8 / 184.0 | 19 |
| VLC direct | 201.0 / 137.4 | 233.6 / 170.0 | 226.9 / 163.3 | 17 |

All 200 cycles passed the neighboring video, browser shutdown and widget deletion checks. Every settled checkpoint had zero retained tile wrappers, proxy registrations, Streamlink sessions and Streamlink cache objects. Anonymous memory on Direct still grew by 27.9 MiB on MPV and 25.9 MiB on VLC between cycles 10 and 50.

A 100-cycle MPV Direct repeat passed with 17 file descriptors and zero tracked objects at every checkpoint. Anonymous memory varied from 131.6 to 181.7 MiB across settled checkpoints and fell from 166.9 at cycle 10 to 152.0 at cycle 100. USS fell from 228.0 to 213.1 MiB. The shorter run's increase did not persist consistently. These measurements do not establish a memory ceiling.

The first MPV browser run queried asynchronous stats too early. The test now requests stats, pumps events for 100 ms and reads the previous sample before closing. MPV reported software decoding and 9.5–29.6 seconds of demuxer cache in a three-cycle browser repeat and 15.6–29.6 seconds in the 100-cycle Direct repeat. This measures buffered time, not allocated bytes. VLC reported dropped frames only. Windows hardware decoding and GPU memory remain untested.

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

### YouTube startup refusal at 1440p

See the [dual 1440p recovery plan and test matrix](YOUTUBE_1440P.md).

**Open · Windows 11, 0.9.0.** The first tile displayed video while the second showed HTTP 403 at startup. The user selected 1440p. The log records seven MPV loading failures (−13) across two sessions and repeated yt-dlp warnings about missing standalone FFmpeg. It does not identify the failed request, tile or selected format. The screenshot supplies the HTTP status. Neither a decoder limit nor an expired link is established.

- [ ] Open the failing video alone at 1440p in a fresh grid. If it plays, add the other video in reverse order. If it fails alone, retry that same video at 1080p. Keep the player and resolver settings fixed. Save **Playback Statistics → Copy report** for each attempt and note which tile failed.
- [ ] Compare the actual video and audio formats, transport and retry history. Trace the first refusal to a playlist, video or audio request and check whether renewal selected the same format. Omit signed URLs and credentials.
- [x] Test initial video and audio refusals independently with [generated media and a playing neighbor](../../tests/real_app/startup_refusal.py). The MPV test checks one shared renewal per failed source, the selected quality, persistent errors and the copied report. The separate [seek test](../../tests/real_app/seek_renewal.py) still passes.
- [x] Check the FFmpeg warning. With identical synthetic yt-dlp metadata, toggling merger availability changed the default download selection. Both runs returned the same full format list used by GridPlayer. Leave the package unchanged unless Windows evidence implicates the merger.

**Changes since 0.9.0** — Best and Auto can try one alternative encoding at the same height before one lower size. Fixed format selections remain pinned. The copied report includes refused and selected heights, numeric YouTube format IDs when available, codecs, lookup number and fallback reason. A rejected audio request does not trigger a video downgrade.

**Verification** — [Generated dual 1440p streams](YOUTUBE_1440P.md#local-results-after-same-height-recovery) passed with software MPV, including the previously failing alternate encoding and default retry cases. Windows hardware and original source validation remain open.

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

Build numbers here describe project milestones. The first Windows package reports version `0.7.0`. The baseline is [commit c0865e4e](https://github.com/AlexStapleton/gridplayer/commit/c0865e4e4db936dd406b44d6cfa5d6f37591e525) on `windows-browser-test` (now `main`). The changes have not been merged into `master`.

## Phase progress

The [roadmap](../ROADMAP.md#browser-streams-and-windows-performance) tracks the detailed checklist for each area. The [original phase table](https://github.com/AlexStapleton/gridplayer/blob/c0865e4e4db936dd406b44d6cfa5d6f37591e525/docs/plans/BROWSER_STREAMS.md#progress) used five phases. Build numbers track packages and can span several phases.

| Phase | Available now | Remaining work |
| --- | --- | --- |
| Phase 1 · Browser discovery | Opt-in Playwright, isolated sessions and handoff to the existing resolvers and players | [Trace the 0.9.0 failure](#browser-discovery-investigation) and confirm each authorized source with a real feed |
| Phase 2 · Selection and diagnostics | Browser Feed ranking, preview hints, track details, Auto fallback, Retry With and sanitized reports | Complete. See the [playback comparison](#phase-2-playback-comparison). |
| Phase 3 · Hardware tuning | [Profiles](#performance-profiles), decoder and resource readings, report export and [two grid benchmarks](#windows-11-validation) | Measure UHD 620 and RTX 5070 Ti decoding, dropped frames and resource use at 1, 4, 9 and 16 tiles for Build 4 |
| Phase 4 · Live recovery and resource management | Shared renewal, cancellation, optional quality reduction and incompatible segment detection | [YouTube recovery](YOUTUBE_1440P.md#implementation-order), [recovery checks](#phase-4-recovery-tests), memory investigation and Windows endurance tests |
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
| 2026-12-28 | 0.10.0 Windows x64 | [Tagged source](https://github.com/AlexStapleton/gridplayer/tree/v0.10.0-windows) · [Windows package checks and publication](https://github.com/AlexStapleton/gridplayer/actions/runs/52242998281) · [Release and checksum](https://github.com/AlexStapleton/gridplayer/releases/tag/v0.10.0-windows) | Retest dual 1440p playback, memory use and hardware decoding on Windows 11. |
| 2026-12-28 | 0.10.1 Windows x64 | [Tagged source](https://github.com/AlexStapleton/gridplayer/tree/v0.10.1-windows) · [Windows package checks and publication](https://github.com/AlexStapleton/gridplayer/actions/runs/52337541149) · [Release and checksum](https://github.com/AlexStapleton/gridplayer/releases/tag/v0.10.1-windows) | Follow the [integration checklist](PR_INTEGRATION.md#remaining-work) on Windows 11. |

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

Proxy renewal now separates requests with different page headers and uses the fresh session for retries and subsequent fragments. Matching concurrent requests share one lookup. The renewal cache discards expired results and their locks even while idle in the local build. Closing a tile cancels queued discovery or a pending page navigation.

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

The 0.10.0 dashboard also shows Windows private committed memory and open handles for GridPlayer and its children. Where available, Windows GPU Process Memory counters give dedicated and shared usage separately. Compare these readings within the same machine and driver. They can include shared allocations across processes. Do not add them to RAM or compare private committed bytes directly to the Linux resident memory measurements above.

- Each stage exports the highest available samples as `peak_private_mib`, `peak_handles`, `peak_gpu_dedicated_mib` and `peak_gpu_shared_mib`. A missing value means unavailable. Samples taken once per second can miss short peaks.
- The dashboard reuses Windows counter buffers and updates only changed table cells. It filters tile data before export without converting each tile to JSON and back during refresh. Closing the dashboard stops polling.
- Auto pressure monitoring now reads available resolutions when playback loads, including a change of feed or language. With simulated drops during generated HLS playback, both software players switched from 180p to 90p, returned to the 180p limit and honored a manual 360p selection with polling off.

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

[Download the 0.10.1 portable ZIP](https://github.com/AlexStapleton/gridplayer/releases/download/v0.10.1-windows/GridPlayer-0.10.1-win64-browser-portable.zip) or [view the release and SHA-256 checksum](https://github.com/AlexStapleton/gridplayer/releases/tag/v0.10.1-windows). Extract the entire folder and start GridPlayer.exe. Keep portable_data in place.

### Build another test ZIP

On the fork, open **Actions → prerelease_github → Run workflow**. Choose
`main` and check **Only build** (`dry_run`). This combination
runs only the Windows browser build. Leave the release controls alone.
Open the successful run and download the artifact ending in
`win64-browser-portable.zip`. Extract the entire folder and launch
`GridPlayer.exe`. Leave the `portable_data` directory in place. Windows 11's
installed Edge handles discovery. The artifact expires after 14 days.
