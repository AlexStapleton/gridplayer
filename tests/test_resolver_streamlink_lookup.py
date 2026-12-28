"""A link no plugin of Streamlink's knows is followed to where it leads the way
the settings say, and only once."""

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from gridplayer.utils.url_resolve import resolver_streamlink
from gridplayer.utils.url_resolve.resolver_streamlink import StreamlinkResolver
from gridplayer.utils.url_resolve.static import NoResolverPlugin


@pytest.fixture
def server():
    """A host with nothing to play, and what it was asked."""

    asked = []

    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append((self.command, dict(self.headers)))

            self.send_response(200)
            self.send_header("Content-Length", "0")
            self.end_headers()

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
def configured(monkeypatch):
    """The settings, as far as a session takes them: a user agent."""

    def _configure(session):
        session.http.trust_env = False
        session.http.headers["User-Agent"] = "Settings"

    monkeypatch.setattr(resolver_streamlink, "configure_session", _configure)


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
