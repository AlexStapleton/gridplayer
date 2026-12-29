# Roadmap

## 0.11.5 YouTube diagnostics

- [x] [Separate video and audio checks](plans/YOUTUBE_1440P.md#windows-0114-single-video-investigation) after an audio-only sample passed while playback failed.
- [x] [Compare the successful two-tile session and three-video restart](plans/YOUTUBE_1440P.md#three-video-restart-on-windows-0114). The first refusal preceded the second tile.
- [x] [Compare direct and proxied samples](plans/YOUTUBE_1440P.md#matched-requests-and-session-isolation) for a supplied video or the Blender control. Verify identical requests locally.
- [x] Reproduce response cookie sharing between YouTube lookups and isolate their sessions. Keep a lookup’s audio and video together.
- [ ] Compare a failing video request directly and through the playback proxy on Windows.

## 0.11.4 dual YouTube playback

- [x] [Handle separate audio refusals and rotate video codecs](plans/YOUTUBE_1440P.md#windows-0113-dual-playback) on the affected tile. Verify both cases with two 1440p MPV players and seeks.
- [x] [Review Morphe](plans/YOUTUBE_1440P.md#morphe-comparison) and filter identifiable ad media from yt-dlp and browser candidates.
- [ ] Check the reported videos on Windows in both opening orders and compare solo playback with two tiles.

## 0.11.3 YouTube recovery

- [x] Reproduce [consecutive video refusals at 1440p and 1080p](plans/YOUTUBE_1440P.md#windows-0112-follow-up) and try one other encoding at the lower resolution. Verify playback, seeks and a second tile locally.
- [ ] Check alternate format availability and first picture on the reported Windows video.

## 0.11.2 YouTube recovery and diagnostics

- [x] Fix [Best selection after a YouTube refusal](plans/YOUTUBE_1440P.md#windows-0111-follow-up) and preserve the final track and HTTP status through cleanup. Verify with multiple 1080p formats and a playing 1440p neighbor.
- [x] [Trace YouTube failures at the default log level](plans/YOUTUBE_1440P.md#reading-the-youtube-failure-log), including renewal, fallback format, first picture and final track status.
- [ ] Identify the cause of the original Windows 1440p refusal and verify the 1080p fallback against the reported source.

## 0.11.1 browser discovery and diagnostics

- [x] Add [one-time interactive Playwright retry](plans/BROWSER_STREAMS.md#click-to-play-investigation) and [YouTube fallback logging](plans/YOUTUBE_1440P.md#windows-0110-follow-up).
- [x] Reproduce and fix [delayed embedded discovery](plans/BROWSER_STREAMS.md#delayed-embedded-players-after-0110) after an early preview on a local fixture.
- [ ] Compare the Windows watch-page report with **Retry With → Playwright** and normal Edge playback. Confirm the failing stage before attributing it to timing.

## 0.11.0 stability and performance

- [x] Move the fork's development branch to [main](https://github.com/AlexStapleton/gridplayer/tree/main), update Windows builds and keep `master` aligned with upstream.
- [x] Verify and close PRs 1–5 as superseded by the 0.10.1 integration.
- [x] Confirm GitHub defaults to `main`, serves the enhanced README and [builds the Windows package](https://github.com/AlexStapleton/gridplayer/actions/runs/52341553982) without publishing a release.
- [x] Fix redirected Streamlink session retention and unused HLS cache retention. Record [Linux playback measurements and counter limitations](plans/BROWSER_STREAMS.md#0110-reload-results).
- [x] [Validate byte ranges during seeks](plans/YOUTUBE_1440P.md#4-validate-byte-ranges-during-seeks) and retest split video and audio renewal with an active neighboring tile.
- [ ] Recheck dual 1440p startup and seeking on the Ryzen desktop, then compare the hardware benchmark on both Windows 11 machines.
- [ ] Use measured dropped frames and decoder usage to tune Auto quality. Preserve explicit stream choices.

## Browser streams and Windows performance

The [integration tracker for PRs 1–5](plans/PR_INTEGRATION.md) records the combined changes, regression tests and remaining Windows checks for 0.10.1.

The [0.10.0 program review](plans/PROGRAM_AUDIT.md) tracks reproduced bugs, fixes, measurements and outstanding Windows checks.

The [implementation tracker](plans/BROWSER_STREAMS.md#phase-progress) records what shipped, test results and remaining work for this fork. Phase numbers identify areas of work. A Windows build can include changes from several phases.

### Phase 1 — Browser discovery

- [ ] [Trace the 0.9.0 discovery failure](plans/BROWSER_STREAMS.md#browser-discovery-investigation). Confirm whether Playwright ran and preserve its first failure when other resolvers also fail.
- [x] Add opt-in Playwright discovery for authorized pages and keep the existing resolver order for other links.
- [x] Limit concurrent browsers, isolate each lookup and close the browser before native playback.
- [x] Hand HLS, DASH and direct media to the existing resolvers, proxy, MPV and VLC.
- [ ] [Repeat the T490 test](plans/BROWSER_STREAMS.md#test-on-windows-11) on a known playable page. Confirm whether the browser and GridPlayer both produce moving video and sound. Record the first failure if they differ.

### Phase 2 — Selection and diagnostics

- [x] Add Browser Feed, preferred format, one-time resolver retries and an explicit saved host rule.
- [x] Show resolver attempts, segment format, retry reason and available decoder counters. Export a sanitized report from failed and playing tiles.
- [x] Compare candidate feeds, flag possible previews and show available resolutions and audio tracks before selection.
- [x] In Auto, move to a compatible feed when the first candidate fails. Preserve explicit selections and report when a chosen feed disappears.
- [x] [Compare both HLS paths](plans/BROWSER_STREAMS.md#phase-2-playback-comparison) on the same authorized source. Record response type, detected format, first-frame time, audio and any stalls.

### Phase 3 — Hardware tuning

- [x] Size Auto quality to the tile and add per-machine height limits and a [reproducible grid benchmark](plans/BROWSER_STREAMS.md#windows-11-validation).
- [x] Add opt-in [performance profiles](plans/BROWSER_STREAMS.md#performance-profiles) for Auto, preserve manual choices and prefer compatible codecs on UHD 620.
- [x] Add a grid dashboard, JSON export and a [local benchmark](plans/BROWSER_STREAMS.md#run-the-portable-benchmark) at 1, 4, 9 and 16 tiles. Verify cleanup on completion and cancellation.
- [x] Add optional Windows private bytes, handle counts and dedicated and shared GPU memory to the dashboard and export peak readings per stage. Verify with simulated counters.
- [x] Reuse available heights while sampling playback pressure. Refresh them on load and verify quality recovery and manual override with MPV and VLC.
- [ ] On the Windows 11 T490 with UHD 620, compare 720p and 480p ceilings using MPV and VLC hardware decoding.
- [ ] On the Windows 11 Ryzen 9950X3D with RTX 5070 Ti, compare unrestricted Auto with a 1080p ceiling.
- [ ] At 1, 4, 9 and 16 tiles, record active decoder, CPU, GPU Video Decode, memory, dropped frames, stalls and startup time.
- [ ] Use those measurements to calibrate machine profiles, quality thresholds and browser concurrency. Keep manual quality choices intact.

### Phase 4 — Live recovery and resource management

**0.10.0 changes** — [YouTube recovery plan](plans/YOUTUBE_1440P.md#implementation-order)

- [x] Prevent rejected cached URLs and late renewals from replacing newer results. Keep concurrent lookups shared.
- [x] Try a compatible encoding at the same resolution before lowering quality. Preserve pinned formats and isolate each tile.
- [x] Verify per-tile diagnostics, cancellation and default retry behavior under repeated refusals.

- [x] Renew expired URLs and headers, share concurrent lookups and cancel discovery when a tile closes.
- [x] Reject recognized incompatible HLS responses and retain recovery for transient failures. Verify other tiles continue playing.
- [x] Resume a refused file range after a single URL renewal. Check the offset, total length and available file validator before continuing.
- [x] Test a single lower-quality fallback for YouTube startup refusals on Best and Auto with generated MPV streams. Preserve fixed quality choices and identify refused tracks in reports.
- [ ] [Investigate the second YouTube tile receiving HTTP 403 at startup](plans/BROWSER_STREAMS.md#youtube-startup-refusal-at-1440p). Compare playback alone, reversed order and lower quality.
- [ ] [Validate dual 1440p playback](plans/YOUTUBE_1440P.md) on the RTX 5070 Ti and UHD 620 separately.
- [ ] [Repeat the two-video YouTube seek test on Windows](plans/BROWSER_STREAMS.md#youtube-seek-retest). Check whether playback resumes after a forward or backward seek while the other tile advances.
- [x] Offer optional quality reduction and recovery under sustained playback pressure.
- [x] Recover a frozen live playlist after sustained buffering when the clock previously advanced. Keep paused and sync-held tiles out of recovery.
- [x] Show per-tile playback state and slow repeated Auto quality upgrades after a failed promotion.
- [x] Test discontinuities, audio synchronization, changes in media format after startup and repeated expiry. Compare native HLS where supported.
- [x] Run at least 50 open, reload and close cycles per player. Check memory growth, remaining browser processes and the effect on neighboring tiles.
- [x] Compare [settled memory during repeated reloads](plans/BROWSER_STREAMS.md#reload-memory-checks) with and without browser discovery on Linux. Release closed tiles’ proxy resources and verify Qt widget deletion.
- [x] Run [50 browser cycles per player](plans/BROWSER_STREAMS.md#extended-browser-runs) with final 15-second readings and checks for retained tiles and proxy registrations.
- [x] Compare private memory against the neighboring video alone and [remove cached sessions for directly matched Streamlink URLs](plans/BROWSER_STREAMS.md#streamlink-retention-and-memory-controls).
- [x] Repeat 50 cycles per driver and source separately after the Streamlink changes. Check anonymous memory, redirect handling and remaining cache objects.
- [ ] Investigate Direct memory fluctuations with native allocation profiling and a time-matched neighboring video control.
- [ ] Repeat 100-cycle direct and browser runs on Windows 11 with hardware decoding. Check private memory, GPU memory and handles after idle periods.
- [ ] Run extended live grids on both Windows machines before adjusting timeout or retry defaults.

### Phase 5 — Windows distribution

- [x] Automate a uniquely named portable x64 ZIP. Check the packaged Playwright driver, local JavaScript discovery with Edge and native playback with both players.
- [ ] [Test the portable ZIP](plans/BROWSER_STREAMS.md#download-the-windows-test-zip) on both machines without development tools. Verify saved rules survive restart.
- [ ] Validate the installer and portable package with and without browser support. Check the user-facing error when Edge is unavailable.
- [ ] Record tested limits, known source compatibility gaps and repeatable release checks before considering a merge.

## Upstream ideas

The remaining sections collect ideas for later. Each one says where it came from. Hardware checks for upstream features are in `NEEDS_TESTING.md`.

## Playback stats for a cell

From the MPV plan, 10.31 (2026-11-11). A panel over a cell with dropped frames, what decodes the video, frames a
second and how much is cached. Since 2026-12-03 part of `docs/plans/VIDEO_INFO.md`, with the stream info overlay
(#185) and the Parameters window's Info tab.

Already decided: mpv's scripts don't become a setting. None of them can be reached in the app. Users' own scripts stay off,
as they would seek and change tracks behind the app's back, once for each video.

## Surviving a GPU reset (MPV)

From the MPV plan, 10.8 (2026-11-11). Left for later: rare, and it can't be tested without forcing resets on a real
Windows PC. Worth doing if someone reports the app closing like this.

What happens today: MPV draws with OpenGL contexts of its own, made without asking to survive a reset. When Windows
resets the GPU's driver, NVIDIA's OpenGL driver is known to close such an app ("lost connection with the display
driver"), as it does most OpenGL apps. Not seen here yet. Mesa on Linux replaces such a context by itself, so there
it should only glitch. VLC Hardware draws with Direct3D and has the same kind of exposure.

How often, at a guess:

- A GPU reset: Windows restarts the driver when something hangs the GPU for 2 s, nearly always a game or another
  GPU-heavy app. On a healthy PC none or one or two a year; more with overclocks, failing cards, buggy laptop drivers.
- A driver update while the app runs: ones you install yourself, you close apps first. Windows Update sometimes puts in
  a display driver quietly, perhaps once or twice a year.
- Not a cause: sleep, plugging monitors, remote desktop. Windows keeps GPU memory across those.
- A render call stuck for good, what a watchdog would catch: never reported, it would take a driver bug. A cleanup
  already stops waiting for it after 5 s, and Reload All brings the videos back.

When it hits, the app closes; unsaved playlist changes are lost.

How it would work:

- Make the contexts with reset notification (`WGL_ARB_create_context_robustness`, the EGL one on Linux).
- Ask `glGetGraphicsResetStatus` once a render round, or once a second.
- On a reset: a new context, every video's render context made again, and the frames drawn again.
- Copy output has only our contexts. Shared shares Qt's, which would need the same. Qt 5's QOpenGLWidget didn't come
  back after a reset; whether Qt 6's does is not tried yet.

What it would cost:

- Speed: nothing to measure, expected. The setting is made once, the check is one cheap call that doesn't wait on the
  GPU, and bounds checking is done in hardware on current GPUs. Run the bench before and after anyway.
- Code: a few hundred lines, on a path that only runs on a real reset, so a bug in it could hide for long.
- Testing: `dxcap -forcetdr` (Windows' optional Graphics Tools) forces a reset. It blanks the screens for a second and
  kills any game running. First step: force one with MPV playing and see what happens today, and build this only if
  the app really closes.

## Restart Now

Talked about 2026-11-19. Some settings work only after a restart (the video driver or MPV's output, when it changes
whether MPV draws with GL; the window system; the language). The "Restart to apply" message only says so. When what
draws the videos is what waits for the restart, the videos already open stay as they are until then rather than being
made again twice, once as a stand-in and once after the restart; the ones opened next take the new settings.

A "Restart Now" button beside it would start the app again with the same playlist and cells, unsaved changes kept as
unsaved. Left for later because it has to work in every package: the Windows exe and installer, the `.app`, the
AppImage, the Flatpak and Snap sandboxes, and from source. And the new copy must wait for the old one to close, or the
single-instance check hands it back to the old one.

## Our own window frame on GNOME

From the move to Qt 6 (`docs/archive/QT6_PLAN.md`, 2026-11-19). GNOME draws no frames for apps on Wayland. Qt draws
its own then: on Qt 6 its adwaita decoration, in GNOME's colours and light or dark as GNOME is, not as the app's theme
is, with a line of ours under its header. That's why Auto in Window system stays on X11 there
(`utils/wayland_frames.py`).

The app could draw a frame of its own: a thin border, its own title bar (title, minimize, maximize, close,
double-click to maximize, moved and resized by the desktop), and a shadow. Qt 6 can tell the desktop where the window
really ends inside the shadow, so maximizing and tiling leave no gaps. Every dialog needs the same frame. Then Auto
could take Wayland on GNOME too.

It would also end a glitch of Qt 6.12's frame: with MPV Shared, the header jumps up and down a few pixels as the window
is resized (Qt's bug, not in 6.11; `docs/findings/KNOWN_ISSUES.md`). Qt's development branch draws the frame apart from the window
from 2026-11-09, which should end it too: try each Qt release.

Another way is the QAdwaitaDecorations plugin, GNOME's look for Qt's frame, but a packaged app has its own Qt and the
plugin must be built for exactly that one: a compiled part to keep up for every Qt release and CPU.

## Looking for files beside a video in the background

From the Parameters window's Audio tab (2026-12-03). The audio and subtitle files beside a video are found by listing
its folder on the GUI thread: every 2 s while the Audio or Subtitles tab is shown (`OfferedFiles`), and each time the
cell's menu opens. That takes 1 ms for 200 files and 20 ms for 5000 on a warm SSD, 0.2-0.3 s for 50000, and far longer
on a network share or a disk that has to spin up, all of it with the window frozen.

- List the folder on another thread, kept in the block's audio and subtitles parts: as the tab is shown, the picked
  video changes, the track list opens, and after Detect, Add File or Remove Files. The 2 s timer goes.
- The list opens at once with what is known; files found meanwhile are added at its end.
- The cell's menu uses the same result.

## Architecture refactor

Kept until the move to Qt 6 was done (said 2026-11-18), so the big diff of each wasn't fought twice. What and in
what order is in `docs/reviews/ARCHITECTURE_REVIEW.md`, a read of the whole app done 2026-11-16. In short: the
managers, connections, commands, actions, menu, block parts, drivers, resolvers and settings are each a closed list
written out by hand in one file, so a feature means editing five to thirteen files, and a plugin could edit none of
them. Each list becomes a registry that things add themselves to.

- If only five are done: `Player`'s hand wiring (1), the flat commands and context (2), the frozen actions and menu
  (3), the settings singletons (7) and the block parts (5); the cheap ones on the way, `[ALL]` as a loop (4),
  resolver and list-format registries (10) and a lifecycle with teardown (16).
- Its "A possible order" goes in steps that each leave the app working, from guard rails and quick registries to a
  plugin loader with one of the app's own features moved onto it.

## Maybe some day

Ideas talked about and put aside. None is wanted soon; they're here so they aren't lost.

### A read-ahead cache for streams on VLC

From the VLC read-ahead notes (2026-10). mpv's demuxer cache reads ahead, keeps what was played and knows which parts
are loaded; VLC 3 has none of that, and libVLC doesn't say how far ahead it has read. Every stream already goes through
the app's own proxy (all but `direct`), a plain relay with no cache, so that is where one would go:

- The proxy keeps the segments it fetched, and reads ahead of the one playing, so a seek back is instant.
- The seek bar shows what the proxy has, as mpv's cache ranges are shown.

Not measured: whether VLC's own `:adaptive-maxbuffer` would read further ahead through the playlists the proxy makes.

### Gamepad hotkeys

Planned 2026-10-07, not started. The plan is in `docs/plans/GAMEPAD.md`:

- SDL2 through `pysdl2` (Qt 6 has no gamepad module), behind an interface so SDL3 can replace it.
- A pad button is a fourth kind of key in the keymap (`Pad LB+A`), beside keyboard, mouse and the mouse drag keys, so
  saving, conflicts and the shortcuts editor work as they do.
- Phases: a spike in every package first, then the bindings, then moving through menus and dialogs, then the sticks.
- Six questions in the plan to answer before building: the library, on by default, default bindings, chords, menus
  in the first phase, the binding format.

### Split mode

Talked about 2026-11-03. A grid mode like tmux or i3: each new video
splits a tile in two, and dragging a line between tiles resizes both sides. Put aside until someone asks for it: most
of its layouts can be made already (Fixed Grid with spans and templates, Free Tiles with snapping, Mosaic), and it
costs a whole mode that works against the videos' shapes.

### An endless canvas for Free Tiles

From the On Window Resize work (2026-10-31). Free Tiles on a page bigger than the window: zoom in and pan around the
tiles, zoom out no further than all of them fitting, Shift and the middle button to pan.

### Lining videos up by the time they were recorded

From the sync offset work (#284, #321, 2026-12). Sync offsets are set by hand or by Line Up Here; cameras write the
time they started recording into the file, which could set them by itself. Put aside: VLC 3 can't read those tags,
and phones write them only to the second.

Keeping synced videos in step as they play was put aside too: two played synced for 10 minutes stayed within 10 ms of
each other, on VLC and on MPV (synthetic 11-minute clips). Measure again before building it, should someone see them
drift.

### More for the cell overlay

From the overlay work (2026-12-13, `docs/findings/OVERLAY.md`). Left for when someone asks:

- Keep Up on one cell: its overlay never hides, saved with the playlist.
- Show All Overlays, an action with no default key: every overlay up until chosen again or Esc.
- More marks: audio and subtitle delay, stream quality, a locked tile.
- One control bar at the window's edge for the cell under the pointer, so cells carry nothing (for walls of 16 and
  more, but it changes how people work).
- Full controls popping out beside a tiny cell: a new popup window, with the macOS, mixed-DPI and Wayland placement
  traps.
- Clicking parts of the overlay on the cell to hide them.
- Edge bands: the top of the cell shows the title, the bottom the controls. Hard for new users to find.

Turned down: gestures on the picture (they clash with pan, zoom to selection and drag to swap), a press-and-hold
radial menu (it clashes with click to pause), and a colour taken from the picture (no cheap frame pixels with
hardware video, and it would flicker).
