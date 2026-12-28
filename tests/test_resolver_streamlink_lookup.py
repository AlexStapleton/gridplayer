"""A link no plugin of Streamlink's knows is followed to where it leads the way
the settings say, and only once."""

import gc
import threading
import weakref
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from gridplayer.utils.url_resolve import resolver_streamlink
from gridplayer.utils.url_resolve.resolver_streamlink import StreamlinkResolver
from gridplayer.utils.url_resolve.static import NoResolverPlugin


@pytest.fixture
def server():
    """A host with a missing page and a redirect to a live playlist."""

    asked = []

    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append((self.command, dict(self.headers)))

            if self.path == "/redirect":
                self.send_response(302)
                self.send_header("Location", "/live.m3u8")
            else:
                self.send_response(200)
            body = (
                b"#EXTM3U\n#EXT-X-MEDIA-SEQUENCE:7\n#EXTINF:2,\nclip.ts\n"
                if self.path == "/live.m3u8"
                else b""
            )
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if self.command == "GET":
                self.wfile.write(body)

        do_HEAD = do_GET

        def log_message(self, *args): ...

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    httpd.asked = asked
    httpd.url = f"http://127.0.0.1:{httpd.server_port}/live"
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    yield httpd

    httpd.shutdown()
    httpd.server_close()


@pytest.fixture(autouse=True)
def configured(monkeypatch, tmp_path):
    """The settings, as far as a session takes them: a user agent."""

    def _configure(session):
        session.http.trust_env = False
        session.http.headers["User-Agent"] = "Settings"

    monkeypatch.setattr(resolver_streamlink, "configure_session", _configure)
    monkeypatch.setattr("streamlink.cache.CACHE_DIR", tmp_path)


def test_a_link_no_plugin_knows_is_followed_once_as_the_settings_say(server, mocker):
    assert StreamlinkResolver.is_able_to_handle(server.url)
    assert server.asked == []

    resolver = StreamlinkResolver(server.url, headers={"X-List": "1"})
    close = mocker.spy(resolver._session.http, "close")
    with pytest.raises(NoResolverPlugin):
        resolver.resolve()

    close.assert_called_once_with()

    ((method, headers),) = server.asked

    assert method == "HEAD"
    assert headers["User-Agent"] == "Settings"
    assert headers["X-List"] == "1"


def test_redirect_does_not_retain_the_lookup_session(server):
    url = server.url.removesuffix("live") + "redirect"
    resolver = StreamlinkResolver(url, headers={"X-List": "1"})
    session = weakref.ref(resolver._session)
    assert resolver._plugin.module == "hls"
    assert resolver._plugin.url == server.url + ".m3u8"
    assert [headers["X-List"] for _, headers in server.asked] == ["1", "1"]
    del resolver
    gc.collect()
    assert session() is None


def test_completed_hls_lookup_releases_unused_cache(server):
    resolver = StreamlinkResolver(server.url + ".m3u8")
    cache = weakref.ref(resolver._plugin.cache)
    assert resolver.resolve().is_live
    del resolver
    gc.collect()
    assert cache() is None


@pytest.mark.parametrize("custom", [True, False])
def test_custom_and_dirty_caches_keep_their_exit_handler(server, mocker, custom):
    resolver = StreamlinkResolver(server.url + ".m3u8")
    plugin = resolver._plugin
    mocker.patch.object(resolver_streamlink, "is_user_plugin", return_value=custom)
    if not custom:
        mocker.patch.object(
            type(plugin.cache),
            "_dirty",
            new_callable=mocker.PropertyMock,
            return_value=True,
        )
    unregister = mocker.patch.object(resolver_streamlink.atexit, "unregister")
    resolver_streamlink._release_hls_cache(plugin)
    unregister.assert_not_called()


def test_failed_hls_lookup_releases_unused_cache(server, monkeypatch):
    def fail(self):
        raise NoResolverPlugin

    monkeypatch.setattr(StreamlinkResolver, "_streams_of_plugin", fail)
    resolver = StreamlinkResolver(server.url + ".m3u8")
    cache = weakref.ref(resolver._plugin.cache)
    with pytest.raises(NoResolverPlugin):
        resolver.resolve()
    del resolver
    gc.collect()
    assert cache() is None
