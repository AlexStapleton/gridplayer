"""Check a trusted local plugin with the proxy and a separate playing tile."""

from unittest.mock import patch

from gridplayer.utils import streamlink_plugins
from tests.real_app.driver import RangesHandler

SETTINGS = {"streaming/streamlink_plugins": True}

PLUGIN = r"""
import re
from streamlink.plugin import Plugin, pluginmatcher
from streamlink.stream.http import HTTPStream

@pluginmatcher(re.compile(r"http://127\.0\.0\.1:\d+/fixture$"))
class Fixture(Plugin):
    def _get_streams(self):
        self.title = "Plugin title"
        media = self.url.removesuffix("fixture") + "a.mp4"
        self.session.http.cookies.set("site", "local", domain="127.0.0.1")
        return {"720p": HTTPStream(self.session, media, headers={"X-Fixture": "ok"})}

__plugin__ = Fixture
"""


def scenario(d):
    class Host(RangesHandler):
        def do_GET(self):
            if self.headers.get("X-Fixture") != "ok" or "site=local" not in (
                self.headers.get("Cookie", "")
            ):
                return self.send_error(403)
            return super().do_GET()

    base = d.serve(d.media.folder, Host)
    folder = d.out / "plugins"
    folder.mkdir(exist_ok=True)
    (folder / "gp_fixture.py").write_text(PLUGIN, encoding="utf-8")
    with patch.object(streamlink_plugins, "plugins_dir", return_value=folder):
        d.open(f"{base}/fixture", d.media.feature)
        tile = d.wait_for_cell("/fixture")
        neighbor = d.wait_for_cell("feature.mkv")
        d.check("title learned during lookup", tile.title == "Plugin title", tile.title)
        d.wait_until(
            lambda: tile.time > 500 and neighbor.time > 500, "both pictures advance"
        )
