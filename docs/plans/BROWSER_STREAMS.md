# Playwright and Streamlink implementation plan

[Roadmap](../ROADMAP.md) · [Baseline evidence](UPSTREAM_REVIEW.md) · [Legacy implementation](https://github.com/AlexStapleton/gridplayer/tree/b413728f/gridplayer/utils/url_resolve)

## Try the prototype

1. Extract the Windows browser artifact and the portable ZIP inside it to a new
   folder. Launch GridPlayer.exe. Build e491ab1b requires a discoverable Edge or
   Chrome installation or an explicit browser path. The updated packaging scripts
   add a private browser to the Windows browser ZIP. No Python installation or existing browser profile
   is needed. For a source checkout, install the browser extra with
   `uv sync --extra browser`. Outside Windows install Chromium with
   `uv run --extra browser playwright install chromium` or set GP_CHROMIUM_PATH.
2. Paste an authorized **event URL**. After normal resolution fails, choose
   **Browse in tile** on each web page. A direct HTML response now offers
   this action without three automatic retries. The page appears inside the
   loading cell. Click Play
   there if required. Use Stop to cancel. Discovery has a 60-second limit.
3. On a single-video page, a playlist matching the page's `src` query
   or a unique visible source field starts automatically once observed in
   the main frame. Other preloads stay selectable. **Play detected stream** tries up to
   three sources automatically when pressed. Use the arrow to cycle through
   individual requests. Press the chosen source to try only that one. Labels
   show the type and host. Multiple requests may be variants of the same feed.
   A single new source after a page click starts the handoff automatically.
4. For automatic passive discovery on a trusted host, open Settings → Link
   Resolution → Resolver priority patterns. Add its exact hostname as a host
   pattern and select **Playwright fallback**. This tries a 12-second headless
   session on unsupported pages. An in-tile retry remains available for clicks.
5. Enable debug logging to see candidate kinds, response status, elapsed time and
   the selected handoff. Review logs before sharing because other resolvers and
   native players may record URLs.

Only one discovery runs at once. Up to three candidates are tried, manifests
first. HLS goes to Streamlink, DASH to yt-dlp and direct MP4/WebM to Direct.
The browser closes before native playback. Browser HLS uses the same user agent
in Chromium, Streamlink and the proxy. Browser cookies, login state and custom
headers are not exported. Session-bound streams can still fail.

Interactive mode follows a click or Enter/Space in the player and its child
frames. A playing video can reuse a preloaded URL observed in that same frame.
A blob player with no fresh requests can offer previously seen manifests.
Passive discovery can still select a preview. Neither site is verified live.

## Windows test checklist

Use a fresh extraction. Enable debug logging before starting. Record the build,
machine, time and failing step, and redact signed URLs before sharing logs.

| Test | Steps | Expected result |
| --- | --- | --- |
| Preloaded page | Paste [HLS.js](https://hlsjs.video-dev.org/demo/), choose Browse in tile once | Native playback takes over automatically in the same tile |
| Specific source | Repeat, use the arrow to cycle through requests, then press a numbered source | Only the chosen request is tried. Some requests are variants of one feed |
| Resize and cancel | Resize the grid during discovery, then press Stop and retry | Clicks stay aligned, preview closes and the next lookup starts |
| No media | Open [Example Domain](https://example.com/) and choose Browse in tile | No false stream. Stop works while waiting |
| Parallel playback | Start [direct HLS](https://test-streams.mux.dev/x36xhzz/x36xhzz.m3u8), add a YouTube video and open the demo in a third tile | Seeking one video or cancelling browser discovery leaves the others playing |
| Two browser lookups | Start the demo twice. Stop the first preview | The second lookup proceeds once the single browser slot is free |

### More public test pages

Copy the link address into a tile. If ordinary resolution fails, choose
**Browse in tile**. A preview is muted and limited to four updates per second.
Check smooth motion and audio after the preview closes.

- [Tears of Steel](https://hlsjs.video-dev.org/demo/?src=https%3A%2F%2Fdemo.unified-streaming.com%2Fk8s%2Ffeatures%2Fstable%2Fvideo%2Ftears-of-steel%2Ftears-of-steel.ism%2F.m3u8)
  exercises adaptive playback. Seek forward and back after playback begins.
- [ARTE China](https://hlsjs.video-dev.org/demo/?src=https%3A%2F%2Ftest-streams.mux.dev%2Ftest_001%2Fstream.m3u8)
  exercises selection while new variants arrive. Press **Play detected stream**
  as soon as it becomes available. One click should be enough.
- [Angel One](https://hlsjs.video-dev.org/demo/?src=https%3A%2F%2Fstorage.googleapis.com%2Fshaka-demo-assets%2Fangel-one-hls%2Fhls.m3u8)
  includes separate audio. Check sound and synchronization after seeking.
- [Apple BipBop direct HLS](https://devstreaming-cdn.apple.com/videos/streaming/examples/bipbop_4x3/bipbop_4x3_variant.m3u8)
  is a control for native playback without opening the browser.

## HLS.js demo regression

The [public demo](https://hlsjs.video-dev.org/demo/) preselects Big Buck Bunny.
On b7687c54 the Windows user saw the browser open and both direct HLS links
play, but discovery stopped when the browser closed. The log lacks request
details. In a Linux Chromium reproduction, three playlists loaded before input.
Selecting the default again sent no further request.

The January 1 Windows log showed four HTML failures per page for the four
demo links. A playlist suffix in a query string led Streamlink to parse HTML.
One browser session ended with no recorded reason. The new failure log
includes the safe discovery reason. To retest, paste all four demo pages,
choose **Browse in tile** on each and verify four advancing playback clocks.
Discovery queues one browser at a time. Check that YouTube stays on yt-dlp.

Linux real-app retest with all four public pages and Qt mouse clicks passed.
VLC software initialized all four with sequential clicks. MPV software queued
all four lookups and each playback clock advanced by more than one second
during the same interval. The cloud test excluded its HTTP proxy for local
player connections. Windows GPU decoding and audible output remain unverified.

The updated resolver offers those manifests in the tile before any input.
In the Linux Qt check the demo stayed in one window, the in-tile action
resolved five qualities through Streamlink and the preview closed.
Windows testing and playback of other live sites remain open.

The preview shows a muted headless browser at 800 × 450, capped at four
updates per second while resolving. Only the latest frame is kept. This is
a short-lived interaction surface for clicking and scrolling. Browser-native
popups, text entry and full desktop browsing are outside its scope. Normal
playback still goes through MPV or VLC.

## Windows launch troubleshooting

The 36020152 Windows test build reported “Could not launch Edge or Chromium”
on a Golygoals event before page navigation. That build tried Edge only by
default. It checked the driver version and native playback separately.
The e491ab1b log reported both msedge and chrome as missing at 19:15:26.
No browser reached the event. These errors only establish that Playwright
could not find the programs in its expected locations.

- The browser ZIP includes the matching full browser in
  `_internal/browser`. The packaged self-check must use this copy even on a
  runner with installed browsers. The ordinary Windows package is unchanged.
- An explicit GP_CHROMIUM_PATH takes precedence during normal use. Otherwise
  the portable app tries its bundled browser, Edge and then Chrome.
  The browser uses a fresh profile with its sandbox enabled.
- For the older ZIP, close GridPlayer and run these commands in PowerShell
  from the folder containing GridPlayer.exe. The first run downloads the
  browser into the driver folder. Rerun the block for later launches. Playwright reuses the download.

  ```powershell
  $env:PLAYWRIGHT_BROWSERS_PATH = '0'
  $node = '.\_internal\playwright\driver\node.exe'
  & $node .\_internal\playwright\driver\package\cli.js install --no-shell chromium
  $env:GP_CHROMIUM_PATH = & $node -p "require('./_internal/playwright/driver/package').chromium.executablePath()"
  if (Test-Path -LiteralPath $env:GP_CHROMIUM_PATH) { .\GridPlayer.exe }
  ```

- Check for “Playwright driver failed” versus “Browser launch failed” in the
  log. Launch diagnostics record the target and a reason category without
  copying browser arguments, signed links or local profile paths.
- The Windows workflow now sets GP_CHECK_BROWSER=1 for the extracted app's
  self-check. It must launch the bundled headless browser, evaluate a script on a blank
  page and close the browser before the ZIP can be uploaded.
- Retest the original event in a clean extraction. Record whether a browser
  opens, the launch target and whether Play produces a media request.

## Goal and evidence

A user opens an authorized event in a tile, chooses a feed if needed, presses Play when
required, and watches in MPV or VLC. A schedule or homepage may have many events.
Ask the user to pick one in the tile or paste an event URL. Never choose the
first media request on a directory page.

| Target | First check | Evidence so far | Next live check |
| --- | --- | --- | --- |
| [streameastos.live](https://streameastos.live/) | Homepage to event to player | No matching offline Streamlink plugin | Record event URL shape, frame depth, gestures and media type |
| [streameastol.cx](https://streameastol.cx/) | Event page, including the previously reported Play interaction | No matching offline plugin. User reported a click was required | Compare passive discovery with one user-initiated Play action on a current event |

Streamlink 8.6.3 returned NoPluginError from resolve_url_no_redirect for each root
and a synthetic /watch/example path. This checks installed URL patterns only.
Redirects, live site structure, rights, geography and event availability remain unverified.
Use authorized sources only. Stop at access restrictions or protected media and report
the limitation. Keep credentials, signed links and cookies out of tickets and fixtures.

## Upstream checkpoint

[42 commits reviewed](https://github.com/vzhd1701/gridplayer/compare/ab1435d6...9e3ca89c)
through 9e3ca89c. Playback recovery and shutdown changed. No YouTube-specific
change identified. Integrated locally. Resolved the sole conflict in
`gridplayer/widgets/video_block_opening.py`. Both routes now reset a closed
resolver before dispatch. Open and closed retry tests pass. Test Stop → retry, rapid retries and
closing during discovery before running the Windows comparison.

## Phase 1 · Preserve the playback baseline

- [x] Keep upstream application code and archive the prior implementation.
- [x] Exercise yt-dlp routing, separate audio and a refused renewal that later succeeds.
- [ ] Repeat three-tile playback on the new Windows build using the cases in the
  [comparison](UPSTREAM_REVIEW.md). Keep settings in a fresh portable folder.
- [ ] Compare a local file, a known Streamlink URL and a direct HLS URL on both players.

## Phase 2 · Get one authorized event playing

**Fixture** — tests/test_browser_discovery.py uses tests/support/net.py.
Serve a schedule, an event page with a nested cross-origin player on another loopback
port, a delayed HLS response, a known clip and a non-media page. Use local media
with permission. Default tests run offline. Set GP_TEST_BROWSER=1 to include the Chromium test. The Windows build runs it before packaging.

- [x] Add resolver-order tests before wiring Playwright. Recognized YouTube URLs
  stay exclusive to yt-dlp. Direct media, working Streamlink plugins, local files
  and successful yt-dlp resolutions launch zero browser processes.
- [ ] Check Streamlink's normal plugin match and redirects first. If a supported
  embedded URL is available, pass it to StreamlinkResolver once. Add a small
  site plugin only for a demonstrated stable URL shape. Cover false positives,
  redirects and unsupported hosts. Never download executable plugins from a page.
- [x] Offer **Try in browser** after an unsupported web page, plus an explicit
  per-host opt-in through resolver patterns. Keep default settings unchanged.
  An unavailable browser should offer installation guidance and leave all other
  resolvers usable. Do not trigger a browser from background proxy refresh.
- [x] Use a typed adapter in VideoURLResolverWorker outside the global registry
  so background renewals cannot open a browser. Defer the
  Playwright import and process start until the browser route is actually chosen.
  Use the existing worker and cancellation path. Keep the optional Python extra
  and Windows Edge support independent of the yt-dlp JavaScript runtime.
- [ ] Observe frame and response events before navigation. Track the initiating
  frame and selected event. Hand HLS to the existing Streamlink path where
  supported, and DASH or direct files to compatible existing handlers. Return
  ResolvedVideo and Streams. Never recursively resolve the original event page.

**Pass** — The local event reaches a decoded picture and audio through native playback.
No browser runs on a supported URL or after cancellation. Test once with Playwright absent.

## Phase 3 · Interactive playback and source selection

- [x] Track the latest click or keyboard activation in the tile preview.
  Ignore earlier requests even if responses arrive late, and exclude sibling frames.
- [x] Check up to 512 KiB per browser HLS candidate using Streamlink's HTTP session
  and parser. Require a variant or segment. Skip HTML and empty playlists.
- [x] Offer a numbered choice of network sources inside the loading tile. Test Auto,
  manual selection between two valid HLS URLs on one host, cancellation and preloaded MP4 playback.
- [ ] Test preloaded blob players and distinguish variants from unrelated feeds.
  Do not automate ad or consent clicks.
- [ ] Validate content using response type and bounded data reads. Check HLS
  master and variant playlists, DASH representations, playable segments and
  direct media. Reject HTML, empty manifests and non-playable blob identifiers.
  Capture the underlying network media when available.
- [ ] Group variants by feed. Prefer the active player after the user's gesture.
  Display source, resolution, codec and audio when known. Offer another feed if
  the selected one produces static, stalls or shows the wrong content. A valid
  manifest alone cannot establish the correct event.
- [ ] Cover delayed start, multiple frames, unrelated ads, stale manifests,
  duplicate variants, unavailable events and an explicit user selection.

**Pass** — A two-feed fixture with a decoy opens the chosen feed. Record a live result
for each target independently. Do not mark a site supported from fixture results alone.

## Phase 4 · Keep live playback stable

- [x] Preserve the browser user agent through HLS validation and proxy setup.
  Use the configured network user agent if set.

- [ ] Transfer only required, origin-scoped headers and cookies in memory. Check
  redirect boundaries. Redact logs and never persist signed media URLs in playlists.
- [ ] Close the browser context after handoff. For sources that demonstrably need
  a session, retain only that tile's context with an expiry. Release on Stop,
  source replacement, failed lookup and application exit.
- [ ] Use the upstream renewal path first. For browser-originated media only,
  allow one bounded rediscovery of the chosen feed, with backoff. Cancel late
  results from prior loads. Never change the global refresh key or YouTube retries.
- [ ] Test two independent pages, duplicate URLs, token expiry, 403, disconnect,
  closing during navigation and 20 open/close cycles. Verify no leaked processes,
  cross-tile cookies, continued requests after Stop or unbounded retry loops.

**Pass** — A live fixture recovers after expiry without restarting another tile.
A sustained refusal stops with a useful message and a manual retry option.

## Phase 5 · Windows acceptance and release

- [ ] T490, UHD 620, Windows 11 — start with one concurrent browser lookup, measure
  first picture, CPU, RAM, GPU video decode, frame drops and idle browser count.
  Test 720p and 1080p tiles and avoid forcing AV1 on this hardware.
- [ ] Ryzen 9950X3D, RTX 5070 Ti, Windows 11 — repeat the same tests, add 1440p60,
  mixed YouTube and browser tiles, resizing, seeking and a 30-minute live run.
- [ ] Compare with the baseline on each machine before tuning concurrency or
  tile-fit defaults. Preserve manual quality and native hardware decoding.
- [ ] Package the portable ZIP with and without the optional browser. Check Edge
  discovery, MPV, VLC, Streamlink plugin metadata and clean shutdown on Windows.

## Results log

Append a row for each trial. Use a sanitized host and event type, never private URLs.

| Build | Fixture or site | Playback and interaction | Result | Next action |
| --- | --- | --- | --- | --- |
| ab1435d6 | Both target hosts, offline matching | Streamlink 8.6.3 without redirect | No built-in match for tested paths | Implement local schedule and nested event fixture |
| Prototype | Nested loopback event | Real Chromium, delayed manifest and Streamlink | HLS resolved | Test native playback and a live event |
| Local phase 3 | Nested Chromium player with preview and invalid playlist | User gesture simulated in embedded frame | Valid HLS selected | Test preloaded feeds and same-frame alternatives |
| Local phase 3 | Headless loopback HLS through GridPlayer proxy on Linux | Browser closed before playback | MPV and VLC decoded picture and sound | Repeat with Windows Edge and authorized live events |
| Local upstream integration | Open and closed resolvers | Manual retry followed by regular reload | Both routes passed | Test Windows Stop and retry |
| Local phase 3 | Chromium interactive fixture | Auto, manual choice of second or third request, cancel and preloaded MP4 | Passed | Group variants and add resolution labels |
| Local phase 4 | User-agent-bound loopback HLS | Streamlink validation and proxy session options | Passed | Test redirect and cookie isolation before handling browser credentials |

### Local integration checks through 9e3ca89c

- Linux offscreen pytest with four workers yielded 12,861 passed, 82 skipped
  and one failure in the chapter hover label ellipsis test. The default cloud
  font (OpenAI Sans) fits the whole title. The same test failed on pristine
  upstream. All 22 chapter tests passed on both trees with DejaVu Sans.
- With GP_TEST_BROWSER=1 all 30 discovery tests passed. The separate loopback
  smoke test decoded video and audio through MPV and VLC after Chromium exited.
- Ruff lint and format, ty, both import contracts and the lock check passed.
  Windows packaging and real event playback remain unverified.
