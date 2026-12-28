# Code review log, December 2026

Everything found while adding stream support and in the reviews of the whole app, the small things included, so nothing
has to be found twice. Made 2026-12-26 on `master` at `0d39520` (0.7.0). Line numbers are for that commit.

**How it was done:** four read-only reviews (streaming, playback and drawing, everything else, Windows), then the main
claims checked again. *Checked* says how sure an entry is:

- **run**: seen happening, by running the code
- **read**: the path was read from end to end
- **reported**: a reviewer read or measured it, not checked a second time
- **guess**: needs measuring, or a machine we don't have

Timings were taken on a busy 4-core Linux container. They compare with each other and say nothing exact.

**Status** is `open`, `fixed`, or `partly`. Update it as things land.

## Bugs

| # | What | Where | Checked | Size | Status |
| --- | --- | --- | --- | --- | --- |
| B1 | A failed save empties the playlist file | `models/playlist.py` `save` | run | Small | fixed |
| B2 | The check whether Streamlink knows a link ignores the proxy | `resolver_streamlink.py` `is_able_to_handle` | run | Small | fixed |
| B3 | One resolver going wrong keeps the next from being asked | `url_resolve.py` `resolve_url` | run | Small | fixed |
| B4 | Old cookies written over a login just renewed | `cookies.py` `merge` | run | Small | fixed |
| B5 | A stream's own headers and cookies are dropped | `resolver_streamlink.py`, `resolver_yt_dlp.py` | run | Small, medium | fixed (PR 5) |
| B6 | A VLC process keeps every player it ever had | `instance_process.py:165` | read | Small | fixed (PR 5) |
| B7 | VLC Hardware's one-load-at-a-time guard fails after a close (Linux) | `video_frame_vlc_hw.py:76-99` | read | Small | fixed (PR 5) |
| B8 | No start on Linux without `XDG_RUNTIME_DIR` | `single_instance.py:14-28` | run | Small | fixed (PR 5) |
| B9 | Recent lists out of order past 10 entries | `settings.py:724` | run | Small | fixed (PR 5) |
| B10 | The List window jumps back and drops a rename | `dialogs/media_list.py:2091` | read | Medium | fixed (PR 5) |
| B11 | Closed cells leave signal connections behind | `managers/video_blocks.py:1060-1188` | read | Small | fixed (PR 5) |
| B12 | Resolvers and proxy entries pile up with reloads | `video_block.py:619`, `stream_proxy/server.py:86` | read | Small, medium | fixed (PR 5) |
| B13 | A Streamlink stream shows its link for a title | `resolver_streamlink.py` `title` | run | Small | fixed (PR 1) |
| B14 | An offline Twitch channel says "Couldn't find the video" | `resolver_yt_dlp.py` | run | Small | fixed (PR 1) |
| B15 | A playlist that can't be read closes the app | `managers/playlist.py` `load_playlist_file` | read | Small | fixed |
| B16 | Playlists of plain text with non-ASCII names get wrong addresses | `stream_proxy/wrappers.py:260` | reported | Small | fixed (PR 5) |
| B17 | New settings can reach a proxy session a moment late | `stream_proxy/session.py` `_sync_settings` | reported | Small | fixed (PR 5) |
| B18 | A synced video held at its end is let go again at once | `video_block_sync.py` `follow_clock` | run | Small | fixed (PR 5) |
| B19 | The menu raises where the clipboard can't be read | `utils/files.py` | run | Small | fixed (PR 5) |

**B1.** `write_text` emptied the file before the new text was written, or even encoded. A name that isn't UTF-8 (Linux,
old zips) raised a `UnicodeEncodeError`, which nothing caught: the playlist was left at 0 bytes and the app closed. A
full disk or a crash halfway lost it too. Now `utils/safe_write.py` writes beside the file and puts it in place, and such
names are written as JSON escapes, which read back the same, in older versions too. (W14 for Windows.)

**B2.** A bare Streamlink session followed links no plugin knows: no proxy, forced IPv4, user agent or cookies. The site
saw the real address. Now it's found out while resolving, with the configured session, and asked once instead of twice.

**B3.** Only two exceptions moved on to the next resolver. A plugin's `KeyError`, or yt-dlp finding no streams, ended it.
Now anything does, and the first failure is the one shown. "Offline" and "this is a list" still end it: they are answers.
A plugin folder needs this.

**B4.** yt-dlp hands back its whole jar, and what differed from the store was taken, stale values too. Now a cookie is
taken only if yt-dlp changed it and the store still has what yt-dlp was given. Where two resolves both renew one, the
first to finish is kept; before, it was the last.

**B5.** About a dozen of Streamlink's plugins give a stream its own headers, mostly a `Referer` (cdnbg, douyu, mdstrm,
nos, openrectv, rtpa, telefe...). These now reach the live check and the proxy. **Still open:** cookies a site sets while
resolving, for Streamlink and yt-dlp both (yt-dlp gives them in each format's `cookies`). They need a place in
`StreamSessionOpts`, scoped to their domain, set after `configure_session`, which clears the jar, and never logged.

**B6.** `_players` is only ever added to, so each player's pipe stays open while its process lives. Reported: 100 videos
took the process from 18 open descriptors to 218. At the usual limit of 1024 that is about 500 videos, by arithmetic.
Take the player out in `release_player`, and close its pipe after its loop has stopped, not before: it is called from the
player's own thread. `churn.py` misses it, as it closes everything.

**B7.** `init_semaphore` is taken once and given back twice, on load and in `cleanup`, so each closed player adds a slot
and videos load side by side. The code says that isn't safe on Linux. Give it back only while held.

**B8.** `S_NAME` is never set, so `Path(S_NAME)` raises before there is a window: started by `sudo`, `su`, cron, or in a
container. Fall back to a private folder of the user's, or skip the check. The module has no test.

**B9.** `childKeys()` sorts as text: 0, 1, 10, 11, 2. Only with Maximum size above the default 10. Sort them as numbers.

**B10.** Any change to an item resets the whole model and scrolls to the current row. "Get info" does so up to five times
a second. Change only the rows that differ, and scroll only where the selection moved. Best done with S5.

**B11.** The manager's `all_*` signals are connected to each block and never disconnected; PyQt keeps an object for each.
Reported: 50-59 KB for each closed cell. Disconnect on close, or loop over the blocks instead of a signal per command
(ARCHITECTURE_REVIEW #4 wants that too).

**B12.** `reset_url_resolver` doesn't call `deleteLater()` on the old resolver, a child of the block. In the proxy,
`_streams`, `_sessions`, `_bases`, `_failures` and `_refreshed` are never cleared. Let entries go by their owner, never
by age: a paused video can ask for a segment hours later.

## Speed

| # | What | Where | Checked | Size | Status |
| --- | --- | --- | --- | --- | --- |
| S1 | Software VLC copies the frames of cells nobody sees | `video_frame_vlc_sw.py`, `_sw_sp.py` | read | Small to medium | done (PR 5) |
| S2 | The overlay is painted with every frame on painted outputs | `video_overlay.py` | reported | Medium | open |
| S3 | Building a long DASH playlist takes quadratic time | `stream_proxy/wrappers.py:629` | read | Small | done (PR 5) |
| S4 | Every `Streamlink()` loads the plugin table | several, see below | reported | Small, medium | partly (PR 5) |
| S5 | The List window checks every file as it opens | `dialogs/media_list.py:2315` | reported | Medium | done (PR 5) |
| S6 | Dragging, or the menu with files copied, checks every file | `utils/files.py:113-150` | read | Small | done (PR 5) |
| S7 | Next, Previous and Random work out sort keys twice | `utils/next_file.py:249-292` | read | Small | done (PR 5) |
| S8 | Random on a list whose files are gone tries all of them | `utils/next_file.py:519` | read | Small | done (PR 5) |
| S9 | The seek bar and time repaint when nothing changed | `video_overlay_elements.py:778, 1794` | read | Small | done (PR 5) |
| S10 | Which controls fit is worked out 2-3 times a change | `video_overlay.py` `_fit_controls` | reported | Small | done (PR 5) |
| S11 | yt-dlp's "do you take this link?" always says yes | `resolver_yt_dlp.py:203` | read | Small | done (PR 5) |
| S12 | The right-click menu is built whole each time | `managers/menu.py:69-150` | guess | Small, medium | done (PR 5) |
| S13 | No limit on links resolved at once, 10 connections a host | `url_resolve.py:245`, `stream_proxy/session.py` | guess | Medium | measured, left |
| S14 | Software VLC's frame copy holds the GIL | `vlc_player/rgb_buffer.py` | guess | Small | measured, left |
| S15 | A long live window has every address rewritten, 16 kept | `stream_proxy/wrappers.py` | reported | Small | done (PR 5) |

- **S1.** Single Mode over 16 cells of 1080p30 that play on: about 3.7 GB/s copied for nothing, by arithmetic. MPV
  already skips them (`_is_on_show`); `update_on_show` does nothing for VLC. `_schedule_show`, `_show_frame` and
  `process_image` are the same code in both files. Bench: `EXP=single`, `vlc_sw,vlc_sw_sp`.
- **S2.** MPV Copy (the Linux default) and both software outputs. Reported at 640x360: 0.08 ms a frame with it hidden,
  0.7-0.8 ms with the border of the active cell, 1.1 ms with controls. The benchmarks in `MPV_PERFORMANCE.md` had no
  overlay up. Keep it as a picture, drawn again when it changes. Needs a bench run with the overlay always shown first.
- **S3.** `add_stream` hashes the whole segment list for each segment. `server.add_fragments` was made for this and only
  `HLSProxy` uses it. Reported: 0.52 s for 2000 segments, against 7 ms.
- **S4.** The resolver, `stream_detect.py`, `stream_proxy/session.py`, `network.py`, `add_videos.py`. Pass
  `plugins_builtin=False` where no plugin is looked up, and share one table for the rest. The packages may load all 135
  plugins each time: see W9. `Streamlink.resolve_url` is an `lru_cache` that holds its session, up to
  128 of them. Since B2 the resolver makes one session fewer.
- **S5.** Reported: 0.5 s to open with 20,000 files, 3.6 s with 100,000. Check the rows in view, as thumbnails do.
- **S6.** Every drag-move, and twice for a menu, though only yes or no is wanted. Stop at the first that plays, and keep
  the answer for the drag. Matters on network drives.
- **S7.** Reported at 5,000 files: 100-130 ms a step, 80% of it in `order_key`. Make each key once.
- **S8.** Next stops after 10 missing files, Random never does, and copies its whole set for each.
- **S11.** `GenericIE` takes anything. Warm the patterns up once under the lock, then say yes. Don't just take it out:
  the lock keeps many threads from compiling them at once.

### What came of it

Before and after, on the same busy container (2026-12-26):

| What | Before | After |
| --- | --- | --- |
| B6: handles a VLC process gained over 10 videos | 20 | 0 |
| B11: memory left by each closed cell, stand-in widgets | 51 KB | 3 KB |
| B12: what the proxy keeps with every stream closed | all of it | nothing |
| S1: frames a second copied, one of 4 cells shown big | 100 | 25 |
| S1: the same, window minimized | 100 | 0 |
| S5: List window with 20,000 missing files, to open | 0.45 s | 0.17 s |
| S5: its longest stall after | 879 ms | 10 ms |
| S7: one step in a folder of 5,000 files | 81 ms | 22 ms |
| S8: Random on 5,000 files that are gone | 233 ms | 4 ms |
| S12: the menu made, 94 submenus | 79 ms | 49 ms |

**Measured and left alone:**

- **S13.** 32 threads asking one host for 320 segments made 22 connections: the pool of 10 serves them well enough. A
  limit on links resolved at once is still a guess, and one that hangs would hold the others up.
- **S14.** `memmove` would let other threads run during a copy, but not the interface's own, which makes it. It also has
  to hold the shared memory open, which can keep it from being closed. S1 took away most of the copies.

**Still open:** S2 (the overlay painted with every frame, on painted outputs only: not Windows' default), S8's lack of a limit (each missing file is still looked for once), and on Windows: an installed and a
portable copy share the pipe, VLC options aren't checked as they are typed, and uninstalling leaves the user's data.

## Second pass

Two more reviews, 2026-12-26, of everything after the first pass, the fixes themselves included. All of it was run
unless it says otherwise.

**Mistakes in the fixes, all put right (PR 5):**

- A stream renewed as its link ran out was asked for with its old cookies and headers, and refused again.
- An HLS playlist with a byte order mark before it no longer played (B16).
- The proxy kept a stream for good where its cell closed while it was being served (B12).
- `cookies.txt`'s temporary file, logins in it, stayed on disk where it couldn't be put in place (W14).
- With a second GridPlayer open, each failed try to put the log away cost an older log (W13).
- A synced clip under half a second stayed on "Ended" (B18).
- One slow file held back what was known of the others in the List window (S5).
- Changes made after a called-off Windows shutdown could go unasked about (W10, read only).

**Faster (PR 5):**

| What | Before | After |
| --- | --- | --- |
| A request to the stream proxy, on a connection kept | 44 ms | 1.6 ms |
| 16 requests to it at once, the slowest | 1,050 ms | 75 ms |
| 16 HLS links resolved at once (S4's one table) | 365 ms | 112 ms |
| A move of the mouse over 16 cells | 0.25 ms | 0.14 ms |

The second and third are the reviewer's figures.

**Better for plugins (PR 5):** a cell says which plugin failed, where and why, and what a plugin logs is in the log.

**Decided by the owner, 2026-12-26: videos that aren't there stay in the playlist (P1).** One opened while a drive was away
left them out, with only a line in the log, and saving it then lost them for good. Now each keeps its cell, which says
"File not found", and a save keeps it with all that was set for it. Reload plays it once the file is back. No file is looked
for as a playlist is read, so a network drive that is away no longer holds the player up there; for a file on the network
that fails, whether it is there is found out off the interface's thread (not tried on Windows). In playlists of the oldest
kind, where every line is a path, only a line named as a video, picture or `.strm` file is kept. A cell playing a list
still looks for its file on the interface's thread as it loads.

**For the owner to decide:**

- **P2.** yt-dlp's own plugins work already, from its own folder, and run whatever "Use my Streamlink plugins" says.

**Still open:**

- S2: keeping the overlay as one picture took away 65-90% of its cost with controls. A prototype worked but for the
  spinner. Nothing for Windows' default.
- VLC Hardware on Linux: closing a cell that waits for another to load holds the app for up to 5 s.
- The first link of a run waits some 0.4 s for Streamlink and yt-dlp to be imported.
- MPV: `_time_reads` ticks for paused videos. Shared: each cell's placement is worked out at every paint.

## Small things

- `YOUTUBE_MATCH` in `url_resolve/static.py:10` isn't used.
- The list of what a resolver is lives in five places: the enum, `RESOLVER_NAMES`, `_resolver_map`, `choices.py:743` and
  `resolver_patterns_list.py:557` (ARCHITECTURE_REVIEW #10).
- `dialogs/media_list.py` is 4,466 lines: model, delegate, view, thumbnails, lookups, menus, export. Best split with B10.
- `dialogs/playlist_lists.py` takes `export_m3u` from the List window's module.
- Animated pictures go on ticking while hidden: about 3% of a core for 16 of them when shown.
- Tests in `test_process_crash.py` failed now and then on a busy machine (3 runs of 15 under load, on `0d39520`): their
  process could end before the test was ready for it. It is told when to now: 0 of 20. Fixed (PR 5).
- With the proxy mode on System, the environment's proxy wins over anything set on the session, as `requests` has it.

## For a folder of Streamlink plugins

Tried 2026-12-26 with a prototype outside the repo: a page whose player is made by JavaScript played, switched sizes and
had its title. What it needs:

- B3 (done), and S4's shared table: `load_path` runs every file again each time.
- Each file loaded on its own. Streamlink catches only `ImportError`, so one `SyntaxError` would end the whole folder.
- A setting that is off to begin with and says it runs code from the folder.
- To know: YouTube links never reach Streamlink (`_pick_resolvers`); only `hls`, `http` and `hls-multi` streams are taken;
  the proxy uses a stream's address and headers only, so a plugin's own playlist or segment classes are lost; plugin
  options aren't passed.

## What plays today

Tried 2026-12-26 on Linux with VLC: HLS and DASH links and a page with a `<video>` tag play. A page whose player is made
by JavaScript doesn't, without a plugin. Twitch was offline. YouTube answered 403 to the container's address and is still
to be tried on a normal connection. Not tried: a live Twitch channel, RTSP, and MPV.

## Looked at and left alone

Each of these looks odd and is on purpose, or was measured and isn't worth it:

- **Streaming:** yt-dlp and Streamlink imported late, on the worker; a running resolve not waited for on close
  (`_abandoned`); the settings stamp checked on every request; files fetched in pieces; the live manifest kept for 1 s;
  the live check's extra request; `.m3u8` links fetched first to tell a list from a stream; `_read_info` and
  `web_lists.ytdl` looking alike.
- **Playback:** the render thread looking at every video on each wake (5 us for 16 cells); MPV in several processes, more
  render threads, skipping frames by itself, sleeping cells: all turned down before; VLC's log callback in Python; VLC
  Hardware's slow resize; waiting for players on close.
- **The rest:** the window title checked every 500 ms; settings read on each call (about 1 us); all Settings pages built
  at once, for the search; the 0.4 s of imports at start, spread thin; `os._exit` at the end; `actions.py` at 4,000 lines.

## Windows

Read on Linux, with the sources of Qt, Inno Setup, VLC, mpv, PyInstaller and Python beside it. **Nothing here was run on
Windows**: *Try* says how to see it on a PC. W1 to W9 were read a second time, and since then:

- **W1, W4, W8** were seen happening on Linux, in the code all systems share: a drop with Shift held was taken as a move,
  the screen was kept on with every video closed, and an option VLC doesn't know hung the app.
- **W3** was seen in the VLC 3.0.24 for Windows the package is made from: it has all the filters, 1.2 MB packed.
- **W9** was seen in a small app made with PyInstaller on Linux: 135 plugins loaded for each session without Streamlink's
  metadata, none with it.
- **W2, W5, W6 and W7** still need a try on Windows, and so do the fixes of all nine. The installer's script was not
  compiled either: only Windows can.

| # | What | Where | Size | Status |
| --- | --- | --- | --- | --- |
| W1 | A file dropped from Explorer with Shift held can be deleted | `managers/drag_n_drop.py:346, 370` | Small | fixed (PR 3) |
| W2 | The installer leaves an old `GridPlayer.exe` and libmpv in place | `scripts/windows/installer.iss:31` | Small | fixed (PR 3) |
| W3 | The package lacks VLC's picture and deinterlace filters | `scripts/pyinstaller/build_win.sh:105` | Small | fixed (PR 3) |
| W4 | The screen saver can stay off after the videos, or the app, are gone | `video_blocks.py:1086`, `keepawake.py` | Small | fixed (PR 3) |
| W5 | Playlist icon and "Default apps" point at the wrong places | `generate_file_associations.py:72, 99` | Small | fixed (PR 3) |
| W6 | Upgrades leave old files, and an old yt-dlp version is read | `installer.iss`, `ytdlp_update.py:922` | Small | fixed (PR 3) |
| W7 | No start while another user, or a copy run as admin, has it open | `single_instance.py:13, 174` | Small | fixed (PR 3) |
| W8 | Backslashes in "VLC options" are eaten; a bad option can hang the app | `vlc_player/instance.py:381` | Small to medium | fixed (PR 3) |
| W9 | The package loads all of Streamlink's plugins for each session | `pyinstaller_win.spec:81`, `_mac.spec:89` | Small | fixed (PR 3) |
| W10 | Shutting Windows down with unsaved changes loses them | `managers/window_state.py:87, 175` | Medium | fixed (PR 5) |
| W11 | The folder of the first video opened stays in use | `__main__.py`, `single_instance.py:175` | Small | fixed (PR 5) |
| W12 | "Headphones" does nothing in the package | `build_win.sh` | Small | fixed (PR 5) |
| W13 | A second GridPlayer stops the log, with rotation on | `utils/log_config.py` | Small | fixed (PR 5) |
| W14 | Files put in place don't wait for a virus scanner or OneDrive | `cache.py:216`, `cookies.py:318`, `safe_write.py` | Small | fixed (PR 5) |
| W15 | Many files opened at once start a process each; the menu item stops at 15 | `generate_file_associations.py` | Small | fixed (PR 5) |
| W16 | CI doesn't run the installer or an upgrade | `.github/workflows/build.yml` | Medium | fixed (PR 5) |

- **W1.** Holding Shift is the app's own key for replacing what plays. Qt then proposes a move, the window accepts it as
  such, and Explorer is told the files were moved, which has it delete them. The List window guards against just this
  (`dialogs/media_list.py:1353`) and has a test to copy. Now taken as a copy, or a link, unless it is a cell.
  `proposedAction()` still tells of Shift, which GNOME needs. *Try:* Shift-drag a junk video onto a cell, then look in
  its folder.
- **W2.** No `ignoreversion`, so a file of the same version is skipped. libmpv always says 2.0.0.0, and `GridPlayer.exe`,
  which holds all the app's Python, says only X.Y.Z. A build of a fork installed over 0.7.0 runs the old code. *Until
  then:* uninstall first, or use the portable zip. *Try:* install with `/LOG=setup.log`, look for "Same version".
- **W3.** Only `transform`, `blend` and `scale` are copied. The app asks for `adjust`, `sharpen`, `sepia`, `posterize`,
  `invert`, `grain`, `croppadd` and `deinterlace` too. VLC drivers only; MPV is the default. *Try:* VLC Software,
  Brightness.
- **W4.** The count of playing videos isn't told when a cell is closed or the app quits. The screen saver was turned off
  for the whole session, so it stays off until you log off. The first half is on every system. *Try:* a 1-minute screen
  saver, play, quit, wait.
- **W5.** `{app}\lib\mime.ico` is `{app}\_internal\mime.ico` since PyInstaller 6, and `RegisteredApplications` has to
  name the `\Capabilities` key.
- **W6.** `_internal`, `libVLC` and `libmpv` are taken out before installing, never `{app}` itself, which may hold
  `portable_data`, nor a `lib`, which may be somebody else's. The highest version found is read, for a portable unzipped
  over an older one.
- **W7.** One pipe name for the whole PC, and a `PermissionError` nobody catches before there is a window. The name
  has the user and the session in it now, and one that can't be reached is left be. **Still open:** an installed and a
  portable copy of one user share the pipe.
- **W8.** `shlex.split` turns `C:\temp\vlc.log` into `C:tempvlc.log`, and raises on a quoted folder ending in `\` (both
  run). If VLC couldn't start with the options, single-process drivers waited for ever, on every system, and the
  others closed the app. The video says so now. **Still open:** Settings doesn't check them as they are typed.
- **W9.** Streamlink checks its list of plugins against its own metadata, which the specs don't copy, and loads all 135
  without it. `copy_metadata("streamlink")` in both. This makes S4 much worse in the packages.
- **W10.** The "save?" box opens once Windows is already ending the app. And a shutdown called off leaves `_is_quitting`
  set: closing then quits rather than going to the tray.
- **W11.** A USB stick can't be ejected while the app runs. Also, `gridplayer clip.mp4` typed in a terminal is looked for
  in the running copy's folder, on every system. Make the arguments whole paths, then go to another folder.
- **W12.** VLC's `hrtfs` folder isn't copied, and both players look for it there. Check the macOS script too.
- **W14.** `safe_write.py` tries again for half a second now. The cache and the cookies don't yet: an update of yt-dlp
  can be told as failed, and a link can fail for its cookies.

### Small things on Windows

- Packaged, there was no console, and each log line raised and dropped an error for it. Fixed (PR 5).
- A log file that couldn't be opened stopped the start: a portable copy in a read-only folder. Fixed (PR 5).
- `single_instance.py:102` caught only `EOFError`: any other error of the pipe ended the listener. Fixed with W7.
- A recent file or playlist on a network share that's gone was looked for on the interface's thread. Fixed (PR 5).
- Uninstalling leaves `cookies.txt` with its logins, a downloaded yt-dlp and up to 1 GB of cache.
- The installer had no `MinVersion` (added, PR 5), always needs admin rights, and has Inno's own icon.
- `.gpls` had no default program, and Win+R `gridplayer` didn't work. Fixed (PR 5).
- "Play with GridPlayer" is on `.ts`, `.mod`, `.rec` and `.it`, and not on pictures.
- Chocolatey: a portable upgrade likely failed (`Move-Item -Force` onto folders that exist; changed, PR 5, not tried).
  Upgrading ends a running GridPlayer without asking.
- `release_winget.yml` gives a token to somebody else's action at `@main`: pin it to a commit.
- From source on Python 3.11 or 3.12, more than about 60 VLC processes break `connection.wait`.
- `freeze_support()` came after all the imports, so each VLC process loaded them. Now it's first (PR 5).
- A screenshot named `COM¹` or `CONIN$` isn't seen as reserved.
- A data or install folder with other than plain letters loses Headphones and MPV's shaders. Matters after W12.

**Looked at and left alone:** DirectSound for VLC; VLC's log off for Hardware in one process; `TerminateProcess` at the
end; the patches of VLC's waits and Qt's layered windows; MPV Direct's outputs started one at a time; the job object; the
two DPI fixes; the tray icon's GUID; Chromium's cookies left out; the x64 installer refused on ARM; long paths.
No console windows were found to flash.

**Not covered:** HDR, several GPUs, remote desktop, screen readers, signing and SmartScreen, the contents of a built
package, and most of the video parts, which were skimmed.

## Not covered

Drag and drop, free tiles, arranging and the macOS window code were only skimmed.
