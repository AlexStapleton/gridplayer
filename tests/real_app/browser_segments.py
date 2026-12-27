"""Test both live paths against a bad response, then mislabeled playable video."""

import json
import time

from gridplayer.dialogs.playback_stats import PlaybackDialog
from gridplayer.settings import Settings
from tests.real_app.browser_discovery import SETTINGS as BROWSER_SETTINGS
from tests.real_app.driver import LiveStream, QuietHandler
from tests.real_app.scenarios.live import _picture

SETTINGS = {**BROWSER_SETTINGS, "streaming/hls_via_streamlink": False}


def scenario(d):
    directory = d.media.hls / "v0"
    live = LiveStream(directory)
    bad = True

    class Page(QuietHandler):
        def do_GET(self):
            if self.path.startswith("/watch"):
                body = b"<script>fetch('/live.m3u8')</script>"
                mime = "text/html"
            elif self.path == "/live.m3u8":
                body = live.playlist().encode()
                mime = "application/vnd.apple.mpegurl"
            elif self.path.endswith(".ts"):
                time.sleep(0.15)
                body = (
                    b"GIF89a" + bytes(32768)
                    if bad
                    else (directory / self.path.split("/")[-1]).read_bytes()
                )
                mime = "image/gif"
            else:
                return self.send_error(404)
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    base = d.serve(directory, Page)
    for path, transport in (("watch1", "hls_proxy"), ("watch2", "hls")):
        bad = True
        d.open(f"{base}/{path}?token=secret")
        d.wait_until(lambda path=path: d.cell(path).is_error, "bad media stopped", 15)
        tile = d.cell(path)
        d.check(
            "correct HLS path",
            tile.stream.transport == transport,
            tile.stream.transport,
        )
        d.check(
            "terminal error",
            tile.status.last_error.code == "GIF"
            and not tile.status.last_error.is_retryable,
        )
        d.act(tile, "Playback Statistics")
        dialog = tile.findChild(PlaybackDialog)
        d.check(
            "safe failure report",
            json.loads(dialog.report)["format"] == "GIF"
            and "secret" not in dialog.report,
            dialog.report,
        )
        dialog.close()
        before = Settings().get("streaming/resolver_patterns")
        bad = False
        d.choose(tile, "menu_generator_resolvers", "Playwright")
        d.wait_until(
            lambda tile=tile: tile.is_playable and _picture(tile),
            "mislabeled video plays",
            25,
        )
        frame = _picture(tile)
        d.wait_until(
            lambda tile=tile, frame=frame: _picture(tile) and _picture(tile) != frame,
            "live picture moves",
        )
        d.wait(5)
        d.check(
            "one time",
            tile.stream.forced
            and before == Settings().get("streaming/resolver_patterns"),
        )
        d.act(tile, "Playback Statistics")
        dialog = tile.findChild(PlaybackDialog)
        report = json.loads(dialog.report)
        d.check(
            "HLS comparison",
            report.get("first_frame_ms", 0) > 0
            and report.get("audio", 0) > 0
            and report.get("stalls") == 0,
            report,
        )
        d.check(
            "detected TS",
            json.loads(dialog.report)["format"] == "MPEG-TS",
            dialog.report,
        )
        dialog.close()
        bad = True
        d.wait_until(
            lambda tile=tile: tile.is_error, "invalid media after startup", timeout=30
        )
        d.check("midstream format failure", tile.status.last_error.code == "GIF")
        d.act(tile, "Stop")
        d.change_setting("streaming/hls_via_streamlink", True)

    _fragmented_video(d)


def _fragmented_video(d):
    from pathlib import Path
    from tempfile import TemporaryDirectory

    from tests.real_app.media import _ffmpeg, _pattern

    class Movie(QuietHandler):
        def do_GET(self):
            if self.path != "/fragmented":
                return super().do_GET()
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<script>fetch('video.m3u8')</script>")

    with TemporaryDirectory() as folder:
        directory = Path(folder)
        _ffmpeg(
            *_pattern(12, source="testsrc2"),
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-g",
            "25",
            "-f",
            "hls",
            "-hls_time",
            "2",
            "-hls_segment_type",
            "fmp4",
            "-hls_playlist_type",
            "vod",
            "video.m3u8",
            cwd=directory,
        )
        base = d.serve(directory, Movie)
        d.open(f"{base}/fragmented")
        tile = d.wait_for_cell("/fragmented")
        d.wait_until(lambda: tile.time > 1000, "silent fragmented MP4 plays")
        sample = tile.stream.segment_sample()
        d.check("fragmented MP4", sample and sample.media_format == "fMP4", str(sample))
        d.act(tile, "Stop")
