# GridPlayer browser streams and Windows performance

The fork keeps GridPlayer's existing URL resolution, streaming proxy and playback architecture. Browser support is optional. This plan tracks implementation and local verification separately from the two Windows hardware checks.

## Progress

| Phase | Workspace status | Scope |
| --- | --- | --- |
| 1. Browser discovery | Implemented | Opt-in URL rules, isolated Playwright sessions and handoff to existing resolvers, proxy and MPV/VLC. |
| 2. Selection and diagnostics | Implemented | Feed and protocol selection, fallback, loading status and live statistics. |
| 3. Hardware tuning | Ready for Windows measurements | Per-computer Auto ceiling, built-in hardware decoders and a reproducible HLS grid benchmark. |
| 4. Live recovery and resource management | Implemented | Concurrent renewal, cancellation, repeated opens and optional quality reduction. |
| 5. Windows distribution | Ready for a native build | Separate opt-in x64 package target. Installer and portable app still need testing on Windows. |

## Implementation decisions

1. **Discovery.** Only a matching Playwright rule can launch a browser. YouTube retains its existing handling. One browser runs at a time per app process. Each lookup uses a fresh context with no saved login. Launch and observation each have a 12-second timeout. Observe successful media responses for another 600 ms after the first candidate, within the observation deadline. Keep up to 16 candidates and try up to three automatically. Close Chromium before handing off to the player.
2. **Handoff.** HLS goes to Streamlink with yt-dlp as a fallback, DASH to yt-dlp and MP4/WebM to Direct through the proxy. Preserve the original page and return a `ResolvedVideo`. Only the media request's user agent, referrer and origin carry over from the browser. No DRM handling or interactive login. Ordinary resolver order remains available when automatic discovery fails.
3. **Selection.** Browser Feed applies to the current tile and page. A key derived from media type, scheme, host and path survives rotating query signatures and reordered responses. Query-only variants collapse into one choice. Changing a host or path can invalidate a selection. An unavailable explicit selection reports an error. Choosing Auto clears it. The choice and discovered URLs stay out of the saved playlist.
4. **Diagnostics.** Playback Statistics reads available counters asynchronously. MPV reports the hardware decoder, dropped frames and cached seconds. VLC reports lost pictures. The panel labels missing values as unavailable. The existing decoder and output settings remain in charge of hardware acceleration.
5. **Auto quality.** Fit the available sizes to physical tile height, respecting the local maximum when possible. If every rendition is too large, use the smallest. The optional pressure control samples every two seconds. Three consecutive samples with buffering or at least four lost frames per interval lower the limit by one size. Fifteen quiet samples restore one step. Manual quality, Best and audio-only bypass it. Both the ceiling and pressure control default to off.

## Phase 4 recovery results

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

Each `grid.json` separates startup time from one-second playback samples, with CPU use in units of one logical core (100% per core), player state, tile pixels, quality, drops, buffering, decoder and retry counts. Memory and handle counts are end-of-run samples. A missing metric is unknown. Check for counter resets across reloads. Confirm that hardware decode is active, motion continues, dropped frames stay low and the process tree shuts down. Use the [existing load bench](../../tests/real_app/bench/README.md) for exact frame presentation rates and real footage. Keep machine recommendations provisional until native measurements exist.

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

## Final cloud verification

The default suite with the browser extra finished in 20 minutes 27 seconds with 11,390 passes, 62 skips, 150 deselected real-app scenarios and no failures. Nine Python multiprocessing fork deprecation warnings came from the process crash tests. A focused run after the last adjustments passed 125 tests, including the additional feed selection and pressure checks. The separate browser-free run passed 80 tests. The select real-app runs are described above.

Ruff lint and formatting, Markdown lint, lock consistency and Git whitespace checks passed. The Python wheel built and its metadata limits Playwright to the browser extra. Both Windows recipes passed dry runs and the build scripts passed syntax checks. The Windows package, Edge launch from the packaged app and GPU performance remain unverified on this Linux host.

## Download the Windows test ZIP

On the fork, open **Actions → prerelease_github → Run workflow**. Choose
`windows-browser-test` and check **Only build** (`dry_run`). This combination
runs only the Windows browser build. Leave the release controls alone.
Open the successful run and download the artifact ending in
`win64-browser-portable.zip`. Extract the entire folder and launch
`GridPlayer.exe`. Leave the `portable_data` directory in place. Windows 11's
installed Edge handles discovery. The artifact expires after 14 days.
