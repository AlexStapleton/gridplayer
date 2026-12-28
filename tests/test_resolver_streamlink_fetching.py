"""A stream of a Streamlink plugin is fetched with the headers the plugin gave it."""

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from streamlink import Streamlink
from streamlink.plugin import Plugin
from streamlink.stream.hls import HLSStream, MuxedHLSStream
from streamlink.stream.http import HTTPStream

from gridplayer.utils.url_resolve import resolver_streamlink
from gridplayer.utils.url_resolve.resolver_streamlink import StreamlinkResolver

REFERER = "https://site.example/"

LIVE = "#EXTM3U\n#EXT-X-MEDIA-SEQUENCE:7\n#EXTINF:2,\nseven.ts\n"


@pytest.fixture
def server():
    """A host that turns away whoever comes without the referrer."""

    asked = []

    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append((self.command, dict(self.headers)))

            is_welcome = self.headers.get("Referer") == REFERER
            body = LIVE.encode() if is_welcome else b""

            self.send_response(200 if is_welcome else 403)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()

            if self.command == "GET":
                self.wfile.write(body)

        do_HEAD = do_GET

        def log_message(self, *args): ...

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    httpd.asked = asked
    httpd.url = f"http://127.0.0.1:{httpd.server_port}/live.m3u8"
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


def _resolver(url, make_stream):
    class _Plugin(Plugin):
        def _get_streams(self):
            return {"720p": make_stream(self.session, url)}

    resolver = StreamlinkResolver(url)
    resolver._plugin = _Plugin(Streamlink(), url)
    resolver._plugin.session.http.trust_env = False

    return resolver


def _with_referer(stream_class):
    return lambda session, url: stream_class(session, url, headers={"Referer": REFERER})


@pytest.mark.parametrize("stream_class", [HLSStream, HTTPStream])
def test_whether_it_is_live_is_asked_with_the_streams_own_headers(server, stream_class):
    resolver = _resolver(server.url, _with_referer(stream_class))

    # Both paths receive the same fixed-length live HLS playlist.
    assert resolver.is_live is True
    assert server.asked[-1][1]["Referer"] == REFERER


def test_the_proxy_is_given_them_over_the_sessions(monkeypatch):
    monkeypatch.setattr(StreamlinkResolver, "is_live", True)

    def _stream(session, url):
        return HLSStream(session, url, headers={"user-agent": "Own", "X-A": "1"})

    resolver = _resolver("https://cdn.example/live.m3u8", _stream)

    headers = resolver.streams["720p"].session.session_headers

    assert headers["X-A"] == "1"
    assert [v for k, v in headers.items() if k.lower() == "user-agent"] == ["Own"]


def test_sound_and_picture_apart_are_both_given_them(monkeypatch):
    monkeypatch.setattr(StreamlinkResolver, "is_live", False)

    def _stream(session, url):
        return MuxedHLSStream(session, url, f"{url}?audio", headers={"X-A": "1"})

    stream = _resolver("https://cdn.example/v.m3u8", _stream).streams["720p"]

    assert stream.session.session_headers["X-A"] == "1"
    ((_, audio),) = stream.audio_tracks.items()
    assert audio.session.session_headers["X-A"] == "1"
