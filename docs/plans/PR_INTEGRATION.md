# Integration of pull requests 1–5

GridPlayer [0.10.1 for Windows](https://github.com/AlexStapleton/gridplayer/releases/tag/v0.10.1-windows) integrates the changes from five pull requests on `windows-browser-test`, based on `9dc8ccfc`. The PRs remain open because the integration combines their file changes without merging the original branches.

## Which changes are included?

| PR and reviewed head | Local implementation | Checks |
| --- | --- | --- |
| [#1](https://github.com/AlexStapleton/gridplayer/pull/1) · `c71b52ae` | Fetch streams before reading the title. Recognize yt-dlp's offline error in playback and update trials. | Streamlink title and yt-dlp offline tests |
| [#2](https://github.com/AlexStapleton/gridplayer/pull/2) · `f7164be2` | Save playlists atomically, preserve newer logins, follow redirects once with configured settings, carry plugin headers into playback, continue after resolver errors and hold synced clips at their end. | Safe writes, cookies, resolver order, HTTP probes and real sync playback |
| [#3](https://github.com/AlexStapleton/gridplayer/pull/3) · `454961be` | Fix Explorer drops, installer upgrades and associations, packaged VLC filters, startup, screen saver release and VLC option parsing. | Package layout, option parsing and startup tests. Native Windows validation remains open. |
| [#4](https://github.com/AlexStapleton/gridplayer/pull/4) · `df3f0997` | Add [trusted Streamlink plugins](../../README.md#streamlink-plugins) beside the existing Playwright settings. Plugins are off by default and run Python with the user's permissions. | Loading, edits, errors and simultaneous lookups. Both players played a local plugin stream requiring a cookie and a custom header. |
| [#5](https://github.com/AlexStapleton/gridplayer/pull/5) · `720f7742` | Include the [review follow-ups](../reviews/CODE_REVIEW_2026-12.md) covering tile and process cleanup, missing files, slow drives, shared frames, HLS and DASH efficiency, cookies, startup and partial prereleases. | Proxy ownership, signed URL renewal, playlist round trips, real playback and prerelease notes |

## How the branches fit together

PRs 1–3 target master. PR 4 targets `claude/test-build`, which already combines earlier fixes. PR 5 targets PR 4's branch. PR 5 includes the last two PR 2 sync fixes with different commit IDs. Git's trial merge of heads 4 and 5 produced exactly the tree of head 5. Applying each diff separately would duplicate changes.

The integration therefore uses the cumulative PR 5 tree against the fork, with manual resolutions in 17 files. Of the 130 files changed from the PRs' original master base, 92 match PR 5 byte for byte. The other 38 retain fork behavior, combine changes or include integration fixes. The following choices preserve existing behavior.

- The proxy keeps separate ownership for each tile and shares compatible sessions. Replacing a quality releases the old URLs once the new tracks are ready. An active request can drain before cleanup.
- Streamlink uses one configured lookup session, closes its pool and shares the plugin table. Browser discovery stays opt-in. A selected browser feed cannot silently switch to another resolver. The YouTube shortcut still goes to yt-dlp.
- Keep Playwright's relative Chromium path working after Windows releases the launch folder. Keep VLC startup error reporting and per-tile statistics together.
- Keep the tagged Windows release workflow separate from the general prerelease workflow. The latter supports an earlier run, an optional Mac build and partial results.

## Verification

- The default suite ran in six batches on Linux. 11,715 passed and 62 platform checks skipped. Nine Python multiprocessing warnings came from the process crash tests. The Windows working-folder, packaging and prerelease checks passed again after adding the Chromium path.
- Both software players recovered two expired local HLS streams twice while another video advanced. Closing a tile canceled pending navigation. MPV also switched browser feeds and passed simulated 1440p renewal and same-height fallback with seeks. Separate MPV scenarios passed for split tracks and a refused audio track.
- Both players preserved a missing video, its saved position and external subtitles through a save and reload. The imported scenario now checks actual conditions and handles relative output directories.
- The seven offscreen self-checks passed, including picture and sound decoding, yt-dlp and Playwright. Chromium required running outside the workspace sandbox with its own sandbox enabled.
- The new [plugin scenario](../../tests/real_app/streamlink_plugin.py) uses generated media and an isolated folder. Run it with `uv run python -m tests.real_app.run tests/real_app/streamlink_plugin.py --out build/plugin-check` and a fresh output folder.

### Repeated playback and packaging

Ten open, reload and close cycles passed for each combination of MPV or VLC software playback with browser discovery or direct HLS. In all 40 cycles the neighboring video continued playing. The browser runs made two page visits per cycle and left no child browsers, tile wrappers or proxy registrations. Direct playback needed no proxy for this fixture.

Both players then passed 50 additional browser cycles each with a 15-second final idle period. Every ten cycles the check found 19 file descriptors per player, zero retained tile wrappers and zero proxy entries. The local video continued playing. Measurements below are Linux software playback in MiB with both players running concurrently.

| Player | Private memory at cycle 10 | Cycle 50 before idle | After idle | Anonymous memory at cycle 10 | Anonymous memory after idle |
| --- | ---: | ---: | ---: | ---: | ---: |
| MPV | 205.9 | 231.3 | 278.0 | 191.4 | 208.4 |
| VLC | 201.5 | 208.6 | 207.0 | 184.4 | 189.9 |

MPV's private clean pages rose from 14.6 to 69.7 MiB during the final wait while anonymous memory fell. The private memory increase alone cannot establish a leak. Anonymous memory ended higher than at cycle 10 on both players. Track this separately from the verified cleanup of tiles and proxy registrations. Repeat on Windows before drawing conclusions about hardware playback.

The Windows workflow now checks the unpacked portable ZIP for Streamlink metadata, VLC picture adjustment and deinterlacing plugins, and headphone spatial audio data. The pinned VLC 3.0.24 x64 archive matched its SHA-256 and contained all three VLC resources. The dependency lock and browser extra export passed locally.

The [0.10.1 Windows build](https://github.com/AlexStapleton/gridplayer/actions/runs/52337541149) passed packaged VLC and MPV playback and Edge discovery. The [published ZIP](https://github.com/AlexStapleton/gridplayer/releases/tag/v0.10.1-windows) passed archive validation and matched the published SHA-256. It contains the VLC filters, headphone data and Streamlink metadata.

## Remaining work

- [ ] Check the installer separately, including a same-version upgrade and preservation of portable data.
- [ ] On Windows 11, check Shift-drop, startup, drive removal, VLC filters, trusted plugin reload and Edge discovery. Repeat the [hardware benchmark](BROWSER_STREAMS.md#run-the-portable-benchmark) on both computers and the [original YouTube test](YOUTUBE_1440P.md) on the desktop.
- [ ] Compare the five remote heads again before retiring any PR. This integration carries file changes only. GitHub will not automatically mark those PRs merged. Link the tested integration commit when closing superseded PRs with approval.
