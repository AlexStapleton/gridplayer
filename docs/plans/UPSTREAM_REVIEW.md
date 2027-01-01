# Upstream baseline and YouTube regression

[Current plan](BROWSER_STREAMS.md) · [Previous Windows fork](https://github.com/AlexStapleton/gridplayer/tree/legacy/0.11.5) · [Upstream revision](https://github.com/vzhd1701/gridplayer/commit/ab1435d678654791a48fd31d886120dbad7d1ee3)

## What changed

The parent project's latest published release at integration time was v0.7.0
(015a345b). The baseline uses master at ab1435d6, including the subsequent
Windows scheduling fix for link opening. These are different builds. The shared
base was 0d395209. The fork had 38 unique commits and upstream had 192.
Merge 18277867 retains both histories and deliberately uses upstream's entire
tree. Only packaging automation, tests and documentation are added on top.
The previous browser resolver, proxy customizations, quality profiles and
diagnostics remain available on the archive branch.

[Historical inventory](UPSTREAM_FILES.md) compares the 219 files touched by the
legacy fork with the earlier upstream snapshot 53f365be. The simulated merge
at that snapshot reported 86 conflicting paths. Revisit the behavior of each
feature against current interfaces before considering a port.

## Why preserve the upstream player

A Windows test of the published upstream release started two AV1 1080p60 videos
and a third at 1440p60 with D3D11VA. Each first attempt received HTTP 403
even after refreshing the media URL. The tile retried after one second, the
proxy reused recently resolved streams and the media requests succeeded with
HTTP 206. The 1440p video also resumed after two seeks.

The legacy fork added a generation to the renewal key in 6d3f9e40. An offline
HTTP replay compared two opens inside the ten-second renewal window.

| Simulated response | Upstream release and 53f365be | Legacy fork |
| --- | --- | --- |
| First renewed URL works on its second use | Recovered | Failed |
| Only another new URL works | Failed | Recovered |

This difference makes the retry policy a plausible contributor. Signed URL
identity and the remote server's reasons were unavailable. Preserve the working
policy and keep browser-specific recovery isolated. Keep tile cookies separate.

## Verification

- [Renewal regression](../../tests/test_stream_proxy_refresh.py) exercises a
  transiently refused renewal with a local HTTP server and controlled clock.
- [Resolver regression](../../tests/test_youtube_upstream_baseline.py) checks
  the exclusive route and pairs synthetic 1080p, 1440p and 2160p video with audio.
- The targeted Linux run passed 807 tests. One Windows timer check was skipped.
  The settings tests emitted 50 warnings about fork in a multithreaded process.
- [Windows portable build](https://github.com/AlexStapleton/gridplayer/actions/runs/52620782367)
  checks the extracted package with a bundled local clip in MPV and VLC.
- Live Windows checks remain open. Use a fresh portable folder, open the two
  1080p videos, add the 1440p60 video and seek twice. Then cold-start all three
  together. Check actual decoded sizes, first picture, audio and independent
  seeking. Run both before and after enabling browser support.

## Same three videos, two Windows builds

The December 29 browser prototype (4f8d8cb) and January 1 upstream 0.7.0
sessions both used bundled yt-dlp 2026.12.12. The second log also contains an
older session. Only lines 1393 onward belong to this comparison.

| Video | Prototype | Published 0.7.0 |
| --- | --- | --- |
| ORSHHnYm_P0 | Played after retry | Played after retry |
| uiva-z0L_Jo | 26 streams, failed to open | 27 streams, HLS video with separate audio. Sound failed three times, then both played at 10:15:27 |
| BA0dj6jaQhw | Exhausted three retries | 27 streams, renewed request returned HTTP 403 and retries ended at 10:15:22 |

These separate runs establish that the failure can occur without Playwright.
They do not isolate a particular client, format, network or build change. The
prototype log shows no Playwright discovery and no HLSProxy requests. Source
availability and selection should be captured on the same machine at the same
time before changing player behavior.

### Morphe comparison

Morphe's Android [stream data request](https://github.com/MorpheApp/morphe-patches/blob/99002f12e624a9003d5379faf25a22adb9d04aa1/extensions/shared-youtube/library/src/main/java/app/morphe/extension/shared/spoof/requests/StreamingDataRequest.java#L1125-L1195)
tries a sequence of client responses and returns usable streaming data. Its
[preference check](https://github.com/MorpheApp/morphe-patches/blob/99002f12e624a9003d5379faf25a22adb9d04aa1/extensions/shared-youtube/library/src/main/java/app/morphe/extension/shared/spoof/PreferredClientCheck.java#L32-L78)
tracks failures across distinct videos before suggesting a different default.
Stream information alone does not verify that both tracks can be fetched.

Next experiment, separate from browser discovery. Record selected format IDs,
protocol and per-track status for initial and refreshed requests without logging
signed links. Compare the same small range directly and through the local proxy
using the same request context. For an audio-only refusal, test another compatible
audio track while preserving video. For a refused initial video, test a genuine
alternative transport at the same height when available. Keep these experiments
opt-in, verify first frame and sound, and preserve the upstream default.
