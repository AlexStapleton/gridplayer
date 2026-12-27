"""Optional scenario requiring the browser extra and Chromium, run via real_app.run."""

from gridplayer.dialogs.playback_stats import PlaybackDialog
from gridplayer.models.resolver_patterns import (
    ResolverPattern,
    ResolverPatterns,
    ResolverPatternType,
)
from gridplayer.params.static import URLResolver
from tests.real_app.driver import QuietHandler, RangesHandler

SETTINGS = {
    "streaming/browser_media": "hls",
    "video_defaults/stream_quality": "auto",
    "video_defaults/quality_adapt_delay": 1,
    "streaming/auto_max_height": 180,
    "streaming/resolver_patterns": ResolverPatterns(
        [
            ResolverPattern(
                pattern="127.0.0.1",
                pattern_type=ResolverPatternType.WILDCARD_HOST,
                resolver=URLResolver.BROWSER,
            )
        ]
    ),
}


class Page(QuietHandler):
    def do_GET(self):
        if self.path == "/folder/a.mp4":
            return RangesHandler.do_GET(self)
        pages = {
            "/watch": b"""<script>
                fetch('dash/manifest.mpd').then(() => fetch('hls/master.m3u8'))
            </script>""",
            "/adaptive": b"<script>fetch(['dash/manifest', 'mpd'].join('.'))</script>",
            "/movie": b"<video preload='metadata' src='folder/a.mp4'></video>",
        }
        if self.path not in pages:
            return super().do_GET()
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(pages[self.path])


def scenario(d):
    base = d.serve(d.media.root, Page)
    d.open(f"{base}/watch")
    tile = d.wait_for_cell("watch")
    d.check("HLS preferred over earlier DASH", tile.stream.browser_source == "HLS")
    d.check("Auto observes the local ceiling", tile.stream.quality_playing == "180p")
    d.act(tile, "Playback Statistics")
    dialog = tile.findChild(PlaybackDialog)
    d.wait_until(lambda: dialog.fields["drops"].text().isdigit(), "frame counters")
    dialog.close()
    menu = "menu_generator_browser_feeds"
    name = next(name for name in d.menu(tile, menu) if name.startswith("DASH"))
    d.choose(tile, menu, name)
    d.wait_until(
        lambda: tile.is_playable and tile.stream.browser_source == "DASH", "picked DASH"
    )
    previous = tile.video_driver
    d.act(tile, "Reload")
    d.wait_until(
        lambda: tile.is_playable and tile.video_driver is not previous, "reloaded feed"
    )
    d.check("reload keeps DASH", tile.stream.browser_source == "DASH")
    d.choose(tile, menu, "Auto")
    d.wait_until(
        lambda: tile.is_playable and tile.stream.browser_source == "HLS", "back to HLS"
    )
    d.change_setting("streaming/auto_max_height", 0)
    d.wait_until(
        lambda: tile.stream.quality_playing == "360p" and tile.is_playable,
        "Auto returns to tile size after removing the ceiling",
    )
    sizes = d.menu(tile, "menu_generator_stream_quality")
    d.check(
        "browser found the master playlist",
        {"360p", "180p", "90p"} <= set(sizes),
        sizes,
    )
    d.choose(tile, "menu_generator_stream_quality", "180p")
    d.wait_until(
        lambda: tile.stream.quality_playing == "180p" and tile.is_playable, "180p plays"
    )
    d.check(
        "status follows quality",
        tile.stream.quality_detail() == "Playwright · HLS · 180p",
    )
    d.wait_until(lambda: tile.time > 5000, "segments play after Chromium closes")
    d.open(f"{base}/adaptive", f"{base}/movie")
    dash = d.wait_for_cell("adaptive")
    movie = d.wait_for_cell("movie")
    d.check("DASH fallback", dash.stream.browser_source == "DASH")
    d.check("file fallback", movie.stream.browser_source == "MP4/WebM")
    d.wait_until(lambda: dash.time > 1000 and movie.time > 1000, "DASH and MP4 advance")
