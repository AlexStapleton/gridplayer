"""Exercise ranked browser candidates, automatic recovery and pinned failures."""

from tests.real_app.browser_discovery import SETTINGS as BROWSER_SETTINGS
from tests.real_app.driver import LiveStream, QuietHandler
from tests.real_app.scenarios.live import _picture

SETTINGS = {**BROWSER_SETTINGS, "streaming/hls_via_streamlink": False}


def scenario(d):
    directory = d.media.hls / "v0"
    live = LiveStream(directory)
    pages = []

    class Page(QuietHandler):
        def do_GET(self):
            if self.path == "/compare":
                pages.append(True)
                body = b"""<body><script>
                    fetch('/preview.m3u8').then(() => setTimeout(() => {
                        const player = document.createElement('iframe')
                        player.src = '/player'
                        document.body.appendChild(player)
                    }, 1200))
                </script>"""
                mime = "text/html"
            elif self.path == "/player":
                body = b"""<script>
                    fetch('/bad/live.m3u8').then(()=>fetch('/good/live.m3u8')).then(()=>fetch('/master.m3u8'))
                </script>"""
                mime = "text/html"
            elif self.path == "/preview.m3u8":
                body = (directory / "index.m3u8").read_bytes()
                mime = "application/vnd.apple.mpegurl"
            elif self.path == "/master.m3u8":
                body = (d.media.dubs / "master.m3u8").read_bytes()
                mime = "application/vnd.apple.mpegurl"
            elif self.path.endswith("/live.m3u8"):
                body = live.playlist().encode()
                mime = "application/vnd.apple.mpegurl"
            elif self.path.startswith("/bad/"):
                body = b"GIF89a" + bytes(32768)
                mime = "image/gif"
            elif self.path.startswith("/good/"):
                body = (directory / self.path.split("/")[-1]).read_bytes()
                mime = "video/mp2t"
            else:
                return self.send_error(404)
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    base = d.serve(directory, Page)
    d.open(base + "/compare")
    tile = d.wait_for_cell("/compare", 45)
    d.wait_until(lambda: _picture(tile), "alternate feed shows a frame")
    d.check(
        "Auto recovered once",
        len(pages) == 2 and tile.stream.fallback == "Incompatible segment",
        len(pages),
    )
    menu = "menu_generator_browser_feeds"
    labels = d.menu(tile, menu)
    d.check(
        "preview identified",
        any("Possible preview" in title for title in labels),
        labels,
    )
    d.check(
        "master resolutions",
        any("360p" in title and "180p" in title for title in labels),
        labels,
    )
    d.check(
        "audio languages before selection",
        any("Audio tracks (2)" in title and "en es" in title for title in labels),
        labels,
    )
    bad = next(
        title
        for title, (key, _) in zip(labels[1:], tile.stream.browser_feeds, strict=True)
        if "Live" in title and key != tile.stream.browser_feed
    )
    d.choose(tile, menu, bad)
    d.wait_until(lambda: tile.is_error, "manual feed stays selected")
    d.check(
        "no silent switch", len(pages) == 3 and tile.status.last_error.code == "GIF"
    )
