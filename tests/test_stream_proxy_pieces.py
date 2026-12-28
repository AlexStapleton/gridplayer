"""A file the host gives slowly asked for to its end (Stream.piece_size).

YouTube gave an AV1 file asked for to its end at about its bit rate, and in
pieces of 10 MB at full speed. mpv asks for a file to its end, so the proxy
asks the host a piece at a time and answers mpv as if it were one.
"""

from dataclasses import replace
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest
import requests

from gridplayer.models.stream import (
    HashableDict,
    Stream,
    StreamOrigin,
    Streams,
    StreamSessionOpts,
)
from gridplayer.utils.stream_proxy.server import ProxyRequestHandler, StreamProxyServer

BODY = bytes(range(256)) * 40
PIECE = 1000


class HostHandler(BaseHTTPRequestHandler):
    """Gives a piece asked for, or all from where it's asked for."""

    protocol_version = "HTTP/1.1"

    def do_GET(self):
        asked = self.headers.get("Range")
        self.server.asked.append(asked)
        self.server.connections.append(self.headers.get("Connection"))

        self.server.paths.append((self.path, self.headers.get("X-Generation")))
        if len(self.server.asked) > self.server.refuses_after and (
            self.path != "/fresh.mp4" or self.server.refuse_fresh
        ):
            self._send(HTTPStatus.FORBIDDEN, b"")
            return

        if not asked or self.server.ignores_ranges:
            self._send(HTTPStatus.OK, BODY)
            return

        start, _, end = asked.removeprefix("bytes=").partition("-")
        start = int(start)
        end = min(int(end), len(BODY) - 1) if end else len(BODY) - 1

        total = self.server.new_size if self.path == "/fresh.mp4" else len(BODY)
        if len(self.server.asked) == self.server.bad_piece:
            if self.server.bad_reply.startswith("chunked"):
                self.send_response(HTTPStatus.PARTIAL_CONTENT)
                self.send_header("Content-Range", f"bytes {start}-{end}/{total}")
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()
                if self.server.bad_reply == "chunked-long":
                    self.wfile.write(b"3e9\r\n" + b"x" * 1001 + b"\r\n")
                self.wfile.write(b"0\r\n\r\n")
                return
            if self.server.bad_reply == "wrong-offset":
                start, end = 0, end - start
            else:
                self._send(
                    HTTPStatus.PARTIAL_CONTENT,
                    b"",
                    {"Content-Range": f"bytes {start}-{end}/{total}"},
                )
                return
        self._send(
            HTTPStatus.PARTIAL_CONTENT,
            BODY[start : end + 1],
            {"Content-Range": f"bytes {start}-{end}/{total}"},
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


@pytest.fixture
def host(serving):
    server = ThreadingHTTPServer(("127.0.0.1", 0), HostHandler)
    server.asked = []
    server.connections = []
    server.paths = []
    server.ignores_ranges = False
    server.refuses_after = len(BODY)
    server.refuse_fresh = False
    server.new_size = len(BODY)
    server.bad_piece = None

    return serving(server)


@pytest.fixture
def proxy(serving):
    return serving(StreamProxyServer(("127.0.0.1", 0), ProxyRequestHandler))


def _relayed(host, proxy, piece_size=PIECE):
    address, port = host.server_address

    # as yt-dlp's come, with what to fetch them with
    stream = Stream(
        url=f"http://{address}:{port}/v.mp4",
        protocol="http",
        piece_size=piece_size,
        session=StreamSessionOpts(service="test", session_headers=HashableDict()),
    )

    return proxy.add_stream(stream)


def _get(url, asked=None):
    headers = {"Range": asked} if asked else {}

    return requests.get(url, headers=headers, timeout=5)


def test_to_its_end_it_is_asked_of_the_host_in_pieces(host, proxy):
    response = _get(_relayed(host, proxy), "bytes=100-")

    assert response.status_code == 206
    assert response.headers["Content-Range"] == f"bytes 100-{len(BODY) - 1}/{len(BODY)}"
    assert response.headers["Content-Length"] == str(len(BODY) - 100)
    assert response.content == BODY[100:]

    starts = range(100, len(BODY), PIECE)
    assert host.asked == [f"bytes={at}-{at + PIECE - 1}" for at in starts]


def test_asked_for_with_no_range_it_is_the_whole_file(host, proxy):
    response = _get(_relayed(host, proxy))

    assert response.status_code == 200
    assert "Content-Range" not in response.headers
    assert response.content == BODY
    assert len(host.asked) == -(-len(BODY) // PIECE)


def test_a_piece_asked_for_is_asked_for_as_it_is(host, proxy):
    response = _get(_relayed(host, proxy), "bytes=10-5009")

    assert response.content == BODY[10:5010]
    assert host.asked == ["bytes=10-5009"]


def test_a_file_the_host_gives_whole_is_asked_for_as_it_is(host, proxy):
    response = _get(_relayed(host, proxy, piece_size=None), "bytes=100-")

    assert response.content == BODY[100:]
    assert host.asked == ["bytes=100-"]


def test_a_host_that_gives_no_pieces_is_relayed_as_it_answers(host, proxy):
    host.ignores_ranges = True

    response = _get(_relayed(host, proxy), "bytes=0-")

    assert response.status_code == 200
    assert response.content == BODY
    assert len(host.asked) == 1


def test_a_piece_refused_part_way_cuts_the_answer_short(host, proxy):
    # the player sees it end early, and asks again from where it got to
    host.refuses_after = 2
    url = _relayed(host, proxy)

    with pytest.raises(requests.exceptions.ChunkedEncodingError):
        _get(url, "bytes=0-")
    assert proxy.failure_of(url).status == 403

    assert host.asked == ["bytes=0-999", "bytes=1000-1999", "bytes=2000-2999"]


def _renewable(host, serving):
    address, port = host.server_address
    base = f"http://{address}:{port}"
    old = Stream(
        url=base + "/old.mp4",
        protocol="http",
        piece_size=PIECE,
        origin=StreamOrigin(url="https://example.org/watch", quality="720p"),
        session=StreamSessionOpts("test", HashableDict()),
    )
    calls = []

    def resolve(url, headers):
        calls.append(url)
        fresh = replace(
            old,
            url=base + "/fresh.mp4",
            session=StreamSessionOpts("test", HashableDict({"X-Generation": "new"})),
        )
        return SimpleNamespace(streams=Streams({"720p": fresh}))

    proxy = serving(
        StreamProxyServer(("127.0.0.1", 0), ProxyRequestHandler, resolve_source=resolve)
    )
    return proxy, proxy.register_stream(old), calls


@pytest.mark.parametrize("refuses_after", [1, 3, 9])
def test_seek_renews_once_and_resumes_exactly(host, serving, refuses_after):
    host.refuses_after = refuses_after
    proxy, url, calls = _renewable(host, serving)
    response = _get(url, "bytes=123-")
    assert response.status_code == 206
    assert response.content == BODY[123:]
    assert calls == ["https://example.org/watch"]
    assert host.asked[refuses_after] == host.asked[refuses_after + 1]
    assert host.paths[refuses_after + 1 :] == [("/fresh.mp4", "new")] * (
        len(host.paths) - refuses_after - 1
    )
    assert proxy.failure_of(url) is None


def test_piece_request_keeps_player_connection_policy_local(host, proxy):
    response = requests.get(
        _relayed(host, proxy),
        headers={"Connection": "close", "Range": "bytes=100-"},
        timeout=5,
    )
    assert response.content == BODY[100:]
    assert "close" not in host.connections


@pytest.mark.parametrize("refused", [True, False])
def test_no_loop_or_splice_after_failed_renewal(host, serving, refused):
    host.refuses_after = 2
    host.refuse_fresh = refused
    host.new_size = len(BODY) + 1
    proxy, url, calls = _renewable(host, serving)
    with pytest.raises(requests.exceptions.ChunkedEncodingError):
        _get(url, "bytes=123-")
    assert len(calls) == 1
    assert len(host.asked) == 4
    if refused:
        assert proxy.failure_of(url).status == 403


def test_renewed_piece_session_belongs_to_original_tile(host, serving):
    host.refuses_after = 1
    proxy, url, _ = _renewable(host, serving)
    assert _get(url, "bytes=123-").content == BODY[123:]
    (playback,) = proxy._playbacks.values()
    assert len(playback.sessions) == 2
    assert playback.sessions == proxy._sessions.keys()
    proxy.release_stream(url)


@pytest.mark.parametrize("bad_reply", ["wrong-offset", "empty"])
def test_inconsistent_first_piece_retries_the_requested_offset(host, proxy, bad_reply):
    host.bad_piece = 1
    host.bad_reply = bad_reply
    response = _get(_relayed(host, proxy), "bytes=123-")
    assert response.content == BODY[123:]
    assert host.asked[:2] == ["bytes=123-1122"] * 2


@pytest.mark.parametrize(
    "bad_reply", ["wrong-offset", "empty", "chunked-empty", "chunked-long"]
)
def test_inconsistent_later_piece_stops_without_looping(host, proxy, bad_reply):
    host.bad_piece = 2
    host.bad_reply = bad_reply
    url = _relayed(host, proxy)
    with pytest.raises(requests.exceptions.ChunkedEncodingError):
        _get(url, "bytes=123-")
    assert len(host.asked) == 2
    assert _get(url, "bytes=456-").content == BODY[456:]
