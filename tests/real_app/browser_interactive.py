"""Simulate a user pressing Play in a local iframe on an explicit retry."""

from unittest.mock import patch

from playwright.async_api import BrowserType, Page

from tests.real_app.browser_discovery import SETTINGS as BROWSER_SETTINGS
from tests.real_app.driver import QuietHandler
from tests.real_app.scenarios.live import _picture

SETTINGS = {
    **BROWSER_SETTINGS,
    "video_defaults/network_retry_mode": "off",
    "streaming/hls_via_streamlink": False,
}


def scenario(d):
    class Site(QuietHandler):
        def do_GET(self):
            if self.path == "/watch":
                body = b'<iframe src="/player"></iframe>'
            elif self.path == "/player":
                body = b"""<button onclick="fetch('/hls/master.m3u8')">Play</button>"""
            else:
                return super().do_GET()
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(body)

    base = d.serve(d.media.root, Site)
    d.open(base + "/watch")
    d.wait_until(lambda: d.cell("/watch").is_error, "waiting for Play", 40)
    tile = d.cell("/watch")
    d.check("no automatic clicks", tile.stream.fallback == "No media in frames")
    launch, goto = BrowserType.launch, Page.goto
    visible = []

    async def offscreen(driver, **kwargs):
        visible.append(kwargs["headless"] is False)
        # The test PC may lack a window system.
        kwargs["headless"] = True
        return await launch(driver, **kwargs)

    async def press_play(page, url, **kwargs):
        assert url == base + "/watch"
        response = await goto(page, url, **kwargs)
        await (
            page.frame_locator("iframe")
            .get_by_role("button", name="Play")
            .click(timeout=5000)
        )
        return response

    with (
        patch.object(BrowserType, "launch", offscreen),
        patch.object(Page, "goto", press_play),
    ):
        d.choose(tile, "menu_generator_resolvers", "Playwright (click Play in browser)")
        d.wait_until(
            lambda: tile.is_playable and _picture(tile), "clicked stream plays", 25
        )
    d.check("only one visible launch requested", visible == [True])
    d.check("HLS discovered", tile.stream.browser_source == "HLS")
