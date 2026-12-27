"""Expire two live playlists together while a third tile plays uninterrupted.

Requires the optional browser extra. Only the HTML pages know the next URLs.
"""

from collections import Counter
from threading import Event
from time import monotonic

from tests.real_app.browser_discovery import SETTINGS as BROWSER_SETTINGS
from tests.real_app.driver import LiveStream, QuietHandler
from tests.real_app.scenarios.live import _picture

SETTINGS = {
    **BROWSER_SETTINGS,
    # The proxy sees each playlist request, so renewal can be observed.
    "streaming/hls_via_streamlink": False,
    "video_defaults/network_retry_mode": "times",
    "video_defaults/network_retry_times": 2,
}


def scenario(d):
    directory = d.media.hls / "v0"
    feeds = {name: LiveStream(directory) for name in ("north", "south")}
    pages = Counter()
    denied = set()
    renewed = set()
    generation = 0
    hanging = Event()
    disconnected = Event()

    class Page(QuietHandler):
        def do_GET(self):
            name, _, path = self.path.lstrip("/").partition("/")
            if name == "hanging":
                # No response headers. Closing the tile should disconnect
                # Chromium without waiting out the full discovery timeout.
                self.connection.settimeout(15)
                hanging.set()
                try:
                    if not self.connection.recv(1):
                        disconnected.set()
                except ConnectionError:
                    disconnected.set()
                except TimeoutError:
                    pass
                return
            if name not in feeds:
                return self.send_error(404)
            if not path:
                pages[name] += 1
                script = f"<script>fetch('/{name}/{generation}/live.m3u8')</script>"
                return self.reply(script, "text/html")
            version, _, file = path.partition("/")
            if file == "live.m3u8":
                if version != str(generation):
                    denied.add(name)
                    return self.send_error(403)
                return self.reply(
                    feeds[name].playlist(), "application/vnd.apple.mpegurl"
                )
            if version == str(generation) and file.endswith(".ts"):
                renewed.add(name)
            self.path = "/" + file
            return super().do_GET()

        def reply(self, text, mime):
            body = text.encode()
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    base = d.serve(directory, Page)
    d.open(*(f"{base}/{name}" for name in feeds), d.media.feature)
    tiles = [d.wait_for_cell(name, timeout=45) for name in feeds]
    healthy = d.wait_for_cell("feature.mkv")
    d.check("both streams are live", all(tile.is_live for tile in tiles))

    def moving(tile, frame):
        current = _picture(tile)
        return tile.is_playable and current and current != frame

    for generation in (1, 2):
        before = healthy.time
        started = monotonic()
        denied.clear()
        renewed.clear()
        d.wait_until(lambda: denied == set(feeds), "both manifests expired")
        d.wait_until(
            lambda: renewed == set(feeds), "both fetched new segments", timeout=45
        )
        d.check(
            "healthy tile advanced",
            healthy.is_playable and healthy.time > before + 1000,
        )

        for tile in tiles:
            frame = _picture(tile)
            d.wait_until(
                lambda tile=tile, frame=frame: moving(tile, frame),
                "live picture moves",
            )
        d.check(
            "one discovery per page per generation",
            pages == dict.fromkeys(feeds, generation + 1),
            dict(pages),
        )
        d.note(f"recovered in {monotonic() - started:.1f} seconds")

        if generation == 1:
            # Let the shared ten-second resolution cooldown expire.
            d.wait(12)

    d.open(f"{base}/hanging")
    if d.wait_until(hanging.is_set, "browser navigation pending"):
        d.act(d.cell("hanging"), "Close")
        d.wait_until(
            disconnected.is_set, "closing the tile cancels navigation", timeout=5
        )
