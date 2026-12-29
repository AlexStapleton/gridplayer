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
