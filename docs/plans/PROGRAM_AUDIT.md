# GridPlayer 0.10.0 pre-release review

This review covers the application test suite and the real player on Linux with generated media. It does not certify the Windows package or either GPU.

## Findings and fixes

| Area | Observed behavior | Change and regression check |
| --- | --- | --- |
| Seek renewal | A refused byte range could start a new HTTP session on Streamlink's filler thread. The proxy tracked only the original session, so closing the tile missed the new pool. | Carry the original playback through renewal. Check that both sessions belong to the tile and the bytes after the seek match the original file. |
| Compressed media | The proxy delivered decoded bytes with the upstream gzip header and compressed length. | Drop stale encoding and length headers for gzip and deflate. A generated file now arrives byte for byte. |
| Chunked media | The proxy skipped chunk framing when a server used `Chunked` with a capital C. | Match the encoding case-insensitively, suppress conflicting lengths and send a single terminating chunk. |
| Local proxy access logs | A test signature and bearer header appeared in debug records. | Log response status without raw request targets or headers. Other application and third-party logs may contain private URLs. Review before sharing. |
| Screenshots | A background save could call an overlay after Qt had deleted it. The MPV view scenario raised a runtime error. | Ignore success and failure notifications on closing tiles. File saving still finishes. Test delayed callbacks and the real MPV view. |
| VLC subtitles | Changing subtitle tracks with external commentary attached moved playback from 4.8 s back to 1.2 s. | Skip the extra seek that redraws the current subtitle. Playback reached 6.4 s in the same scenario. The new subtitle can take until the next cue to appear. This scenario is now required to pass. |
| Auto quality | A codec group starting at 1080p could hide a later 720p option. A low ceiling could also pick the first oversized format instead of the smallest. | Compare all available video heights, keep explicit selections and resolver-defined Best and Worst. Cover sparse and mixed codec groups. |
| Test portability | A chapter title fit on a narrow system font and the localhost TLS test inherited the host CA configuration. | Use a deliberately oversized title and isolate the TLS scenario with the existing no-proxy setting. Keep both certificate rejection and the explicit opt-out check. Production TLS defaults are unchanged. |

## Quality lookup cost

A local Python microbenchmark used eight sizes from 144p to 2160p and three codecs per size. Values are the lowest mean time across five batches of 20,000 lookups on the same machine. The comparison measures selection cost only. It does not predict playback FPS or GPU capacity.

| Choice | Before, µs per lookup | After, µs per lookup |
| --- | ---: | ---: |
| Best | 7.91 | 0.26 |
| Explicit 720p AVC | 9.08 | 0.15 |
| Auto, 700-pixel pane with 1080p ceiling | 11.21 | 4.23 |

Named choices no longer construct all four quality alternatives and multiple temporary dictionaries. A bounded cache holds up to 512 parsed quality labels. Each lookup still uses the current stream list.

## Verification

- The full default suite ran in four batches on Linux with 11,505 passes and 62 platform skips. Python 3.12 issued nine warnings about forking from multithreaded process-crash tests. Review the test start method separately before changing production process handling.
- Of 150 real-player scenarios, 98 passed initially, three failed, one was an expected failure and 48 required hardware MPV. All four affected software scenarios passed on focused reruns, bringing software coverage to 102 passes across runs. The MPV subtitle test now waits for Qt to report the exact external file because MPV can display its text first.
- Ruff, formatting, Markdown lint on the changed plans and roadmap, and Git whitespace checks passed.

- The built-in self-check passed Qt, VLC, MPV, yt-dlp, JavaScript discovery in Chromium and picture and sound decoding in both players.
- Generated split-track 1440p playback passed renewal and same-height fallback, including seeks with a second video advancing.
- Two live HLS streams expired together. MPV and VLC recovered both streams, kept the local neighbor playing and canceled a pending navigation when its tile closed.
- See [the memory controls](BROWSER_STREAMS.md#streamlink-retention-and-memory-controls) for earlier resource measurements and [the 1440p plan](YOUTUBE_1440P.md) for the original refusal.

## Remaining validation

1. Use the 0.10.0 portable package. Run the original YouTube pair on the Ryzen desktop, then reverse the order and compare with each video alone. Check the refused track and format in the report if the server still responds with 403.
2. Repeat the [portable grid benchmark](BROWSER_STREAMS.md#run-the-portable-benchmark) with MPV and VLC hardware decoding on each Windows 11 machine. Record actual decoder, GPU engines, memory, handles and drops. Verify the dashboard against Task Manager.
3. Run extended browser and direct reload tests separately for each driver. Check memory after idle periods, redirect handling and the remaining Streamlink cache objects.
4. Replay the [browser discovery failure](BROWSER_STREAMS.md#browser-discovery-investigation) with an authorized, currently available stream. Local recovery scenarios cannot confirm service availability.
