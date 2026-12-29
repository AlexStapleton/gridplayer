# Playwright and Streamlink implementation plan

[Roadmap](../ROADMAP.md) · [Baseline evidence](UPSTREAM_REVIEW.md) · [Legacy implementation](https://github.com/AlexStapleton/gridplayer/tree/b413728f/gridplayer/utils/url_resolve)

## Goal and evidence

A user opens an authorized event in a tile, chooses a feed if needed, presses Play when
required, and watches in MPV or VLC. A schedule or homepage may have many events.
Ask the user to pick one in a visible browser or paste an event URL. Never choose the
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

## Phase 1 · Preserve the playback baseline

- [x] Keep upstream application code and archive the prior implementation.
- [x] Exercise yt-dlp routing, separate audio and a refused renewal that later succeeds.
- [ ] Repeat three-tile playback on the new Windows build using the cases in the
  [comparison](UPSTREAM_REVIEW.md). Keep settings in a fresh portable folder.
- [ ] Compare a local file, a known Streamlink URL and a direct HLS URL on both players.

## Phase 2 · Get one authorized event playing

**First change** — Build deterministic local HTTP fixtures using tests/support/net.py.
Serve a schedule, an event page with a nested cross-origin player on another loopback
port, a delayed HLS response, a known clip and a non-media page. Use local media
with permission. Default tests run offline. Run real browser tests in a separate job.

- [ ] Add resolver-order tests before wiring Playwright. Recognized YouTube URLs
  stay exclusive to yt-dlp. Direct media, working Streamlink plugins, local files
  and successful yt-dlp resolutions launch zero browser processes.
- [ ] Check Streamlink's normal plugin match and redirects first. If a supported
  embedded URL is available, pass it to StreamlinkResolver once. Add a small
  site plugin only for a demonstrated stable URL shape. Cover false positives,
  redirects and unsupported hosts. Never download executable plugins from a page.
- [ ] Offer **Try in browser** after an unsupported web page, plus an explicit
  per-host opt-in through resolver patterns. Keep default settings unchanged.
  An unavailable browser should offer installation guidance and leave all other
  resolvers usable. Do not trigger a browser from background proxy refresh.
- [ ] Add a typed ResolverBase adapter under gridplayer/utils/url_resolve. The
  registry in resolvers.py loads classes while checking exclusivity. Defer the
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

- [ ] Provide a visible isolated browser context for user clicks, nested frames
  and server selection. Allow a timed wait, Cancel and a retry. Ignore unrelated
  popups, downloads and background media. Do not automate ad or consent clicks.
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
