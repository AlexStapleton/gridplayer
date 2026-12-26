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
| B5 | A stream's own headers and cookies are dropped | `resolver_streamlink.py`, `resolver_yt_dlp.py` | run | Small, medium | partly |
| B6 | A VLC process keeps every player it ever had | `instance_process.py:165` | read | Small | open |
| B7 | VLC Hardware's one-load-at-a-time guard fails after a close (Linux) | `video_frame_vlc_hw.py:76-99` | read | Small | open |
| B8 | No start on Linux without `XDG_RUNTIME_DIR` | `single_instance.py:14-28` | run | Small | open |
| B9 | Recent lists out of order past 10 entries | `settings.py:724` | run | Small | open |
| B10 | The List window jumps back and drops a rename | `dialogs/media_list.py:2091` | read | Medium | open |
| B11 | Closed cells leave signal connections behind | `managers/video_blocks.py:1060-1188` | read | Small | open |
| B12 | Resolvers and proxy entries pile up with reloads | `video_block.py:619`, `stream_proxy/server.py:86` | read | Small, medium | open |
| B13 | A Streamlink stream shows its link for a title | `resolver_streamlink.py` `title` | run | Small | fixed (PR 1) |
| B14 | An offline Twitch channel says "Couldn't find the video" | `resolver_yt_dlp.py` | run | Small | fixed (PR 1) |
| B15 | A playlist that can't be read closes the app | `managers/playlist.py` `load_playlist_file` | read | Small | fixed |
| B16 | Playlists of plain text with non-ASCII names get wrong addresses | `stream_proxy/wrappers.py:260` | reported | Small | open |
| B17 | New settings can reach a proxy session a moment late | `stream_proxy/session.py` `_sync_settings` | reported | Small | open |

**B1.** `write_text` emptied the file before the new text was written, or even encoded. A name that isn't UTF-8 (Linux,
old zips) raised a `UnicodeEncodeError`, which nothing caught: the playlist was left at 0 bytes and the app closed. A
full disk or a crash halfway lost it too. Now `utils/safe_write.py` writes beside the file and puts it in place, and such
names are written as JSON escapes, which read back the same, in older versions too.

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
| S1 | Software VLC copies the frames of cells nobody sees | `video_frame_vlc_sw.py`, `_sw_sp.py` | read | Small to medium | open |
| S2 | The overlay is painted with every frame on painted outputs | `video_overlay.py` | reported | Medium | open |
| S3 | Building a long DASH playlist takes quadratic time | `stream_proxy/wrappers.py:629` | read | Small | open |
| S4 | Every `Streamlink()` loads the plugin table | several, see below | reported | Small, medium | open |
| S5 | The List window checks every file as it opens | `dialogs/media_list.py:2315` | reported | Medium | open |
| S6 | Dragging, or the menu with files copied, checks every file | `utils/files.py:113-150` | read | Small | open |
| S7 | Next, Previous and Random work out sort keys twice | `utils/next_file.py:249-292` | read | Small | open |
| S8 | Random on a list whose files are gone tries all of them | `utils/next_file.py:519` | read | Small | open |
| S9 | The seek bar and time repaint when nothing changed | `video_overlay_elements.py:778, 1794` | read | Small | open |
| S10 | Which controls fit is worked out 2-3 times a change | `video_overlay.py` `_fit_controls` | reported | Small | open |
| S11 | yt-dlp's "do you take this link?" always says yes | `resolver_yt_dlp.py:203` | read | Small | open |
| S12 | The right-click menu is built whole each time | `managers/menu.py:69-150` | guess | Small, medium | open |
| S13 | No limit on links resolved at once, 10 connections a host | `url_resolve.py:245`, `stream_proxy/session.py` | guess | Medium | open |
| S14 | Software VLC's frame copy holds the GIL | `vlc_player/rgb_buffer.py` | guess | Small | open |
| S15 | A long live window has every address rewritten, 16 kept | `stream_proxy/wrappers.py` | reported | Small | open |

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
  plugins each time: see the Windows section. `Streamlink.resolve_url` is an `lru_cache` that holds its session, up to
  128 of them. Since B2 the resolver makes one session fewer.
- **S5.** Reported: 0.5 s to open with 20,000 files, 3.6 s with 100,000. Check the rows in view, as thumbnails do.
- **S6.** Every drag-move, and twice for a menu, though only yes or no is wanted. Stop at the first that plays, and keep
  the answer for the drag. Matters on network drives.
- **S7.** Reported at 5,000 files: 100-130 ms a step, 80% of it in `order_key`. Make each key once.
- **S8.** Next stops after 10 missing files, Random never does, and copies its whole set for each.
- **S11.** `GenericIE` takes anything. Warm the patterns up once under the lock, then say yes. Don't just take it out:
  the lock keeps many threads from compiling them at once.

## Small things

- `YOUTUBE_MATCH` in `url_resolve/static.py:10` isn't used.
- The list of what a resolver is lives in five places: the enum, `RESOLVER_NAMES`, `_resolver_map`, `choices.py:743` and
  `resolver_patterns_list.py:557` (ARCHITECTURE_REVIEW #10).
- `dialogs/media_list.py` is 4,466 lines: model, delegate, view, thumbnails, lookups, menus, export. Best split with B10.
- `dialogs/playlist_lists.py` takes `export_m3u` from the List window's module.
- Animated pictures go on ticking while hidden: about 3% of a core for 16 of them when shown.
- Two tests in `test_process_crash.py` fail now and then on a busy machine (3 runs of 15 under load, on `0d39520`): they
  start a real process that can end before the test is ready for it.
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

The review of the Windows code is under way; its findings go here.

## Not covered

Drag and drop, free tiles, arranging and the macOS window code were only skimmed.
