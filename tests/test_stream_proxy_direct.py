"""A plain file behind a login, relayed by the proxy.

libVLC has no option for a cookie -- its http access offers a referrer and
a user agent and nothing else -- so a URL that needs one cannot be handed
over. It is still a file once the proxy is in the way, so the byte ranges
a seek asks for have to survive the trip.
"""

import gzip
import logging
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
import requests

from gridplayer.utils.stream_proxy.server import ProxyRequestHandler, StreamProxyServer
from gridplayer.utils.url_resolve.resolver_base import DirectResolver
from tests.conftest import LOGIN

BODY = bytes(range(256)) * 64


class VaultHandler(BaseHTTPRequestHandler):
    """Stands in for a host that serves nobody who is not logged in."""

    protocol_version = "HTTP/1.1"

    def do_GET(self):
        self.server.seen.append(dict(self.headers))

        if self.headers.get("Cookie") != LOGIN:
            self.send_response(HTTPStatus.FORBIDDEN)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        if self.path == "/compressed":
            self._send(HTTPStatus.OK, gzip.compress(BODY), {"Content-Encoding": "gzip"})
            return
        if self.path == "/chunked":
            self.send_response(HTTPStatus.OK)
            self.send_header("Transfer-Encoding", "Chunked")
            self.end_headers()
            self.wfile.write(b"%X\r\n%s\r\n0\r\n\r\n" % (len(BODY), BODY))
            return

        wanted = _wanted_range(self.headers.get("Range"))

        if wanted is None:
            self._send(HTTPStatus.OK, BODY)
            return

        start, end = wanted

        self._send(
            HTTPStatus.PARTIAL_CONTENT,
            BODY[start : end + 1],
            {"Content-Range": f"bytes {start}-{end}/{len(BODY)}"},
        )

    def _send(self, status, body, headers=None):
        self.send_response(status)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Accept-Ranges", "bytes")

        for name, value in (headers or {}).items():
            self.send_header(name, value)

        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        """Quiet, the test is not interested"""


def _wanted_range(header):
    if not header:
        return None

    start, _, end = header.removeprefix("bytes=").partition("-")

    return int(start), int(end) if end else len(BODY) - 1


@pytest.fixture
def upstream(serving):
    server = ThreadingHTTPServer(("127.0.0.1", 0), VaultHandler)
    server.seen = []

    return serving(server)


@pytest.fixture
def proxy(serving):
    return serving(StreamProxyServer(("127.0.0.1", 0), ProxyRequestHandler))


def _relayed(upstream, proxy, path="/vault/video.mp4"):
    """The URL VLC would be given for a file on the upstream host."""

    address, port = upstream.server_address

    stream = DirectResolver(f"http://{address}:{port}{path}").streams["generic"]

    assert stream.protocol == "http"

    return proxy.add_stream(stream)


class TestTheRelay:
    def test_the_login_is_attached_on_the_way_out(self, local_login, upstream, proxy):
        """Without it the host answers 403, which is the whole problem."""

        response = requests.get(_relayed(upstream, proxy), timeout=5)

        assert response.status_code == 200
        assert response.content == BODY

    def test_a_seek_gets_the_bytes_it_asked_for(self, local_login, upstream, proxy):
        """VLC seeks with a Range, and gets nowhere if the relay eats it."""

        response = requests.get(
            _relayed(upstream, proxy), headers={"Range": "bytes=100-199"}, timeout=5
        )

        assert response.status_code == 206
        assert response.content == BODY[100:200]
        assert response.headers["Content-Range"] == f"bytes 100-199/{len(BODY)}"

    def test_what_vlc_sends_is_not_overwritten_by_the_login(
        self, local_login, upstream, proxy
    ):
        """One request, carrying both the cookie and what was asked for."""

        requests.get(
            _relayed(upstream, proxy), headers={"Range": "bytes=0-9"}, timeout=5
        )

        sent = upstream.seen[-1]

        assert sent["Cookie"] == LOGIN
        assert sent["Range"] == "bytes=0-9"


@pytest.mark.parametrize("path", ["/compressed", "/chunked"])
def test_proxy_preserves_media_after_http_decoding(local_login, upstream, proxy, path):
    response = requests.get(_relayed(upstream, proxy, path), timeout=3)
    assert response.content == BODY


def test_proxy_access_log_omits_credentials(local_login, upstream, proxy, caplog):
    caplog.set_level(logging.DEBUG, logger="ProxyRequestHandler")
    url = _relayed(upstream, proxy, "/vault/video.mp4?sig=private-token")
    response = requests.get(
        url, headers={"Authorization": "Bearer private-header"}, timeout=3
    )
    assert response.content == BODY
    messages = [r.message for r in caplog.records if r.name == "ProxyRequestHandler"]
    assert messages
    assert "private-token" not in str(messages)
    assert "private-header" not in str(messages)
