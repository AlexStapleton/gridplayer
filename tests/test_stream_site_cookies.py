"""The cookies a site sets while its link is resolved go with its stream, each to
the host it is for, and never into the log."""

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest
import requests
from streamlink import Streamlink

from gridplayer.models.stream import (
    HashableDict,
    Stream,
    StreamCookie,
    StreamOrigin,
    Streams,
)
from gridplayer.models.stream import StreamSessionOpts as Opts
from gridplayer.utils.stream_proxy import session as proxy_session
from gridplayer.utils.stream_proxy.server import ProxyRequestHandler, StreamProxyServer
from gridplayer.utils.url_resolve import resolver_yt_dlp, site_cookies
from gridplayer.utils.url_resolve.site_cookies import (
    cookies_of_format,
    cookies_of_session,
    put_cookies,
)

SECRET = "s3cret-value"

SAID = (
    f'tok="{SECRET}"; Domain=.cdn.example; Path=/; Secure;'
    " k=v; Domain=cdn.example; Path=/x; Expires=1999999999"
)


@pytest.fixture(autouse=True)
def stored(monkeypatch):
    """The cookies the user has stored."""

    jar = Streamlink(plugins_builtin=False).http.cookies
    monkeypatch.setattr(site_cookies, "cookie_jar", lambda: jar or None)
    monkeypatch.setattr(site_cookies, "cookies_stamp", object)

    return jar


def test_yt_dlps_are_read():
    k, tok = cookies_of_format({"cookies": SAID})

    assert (k.name, k.value, k.domain, k.path) == ("k", "v", "cdn.example", "/x")
    assert (tok.name, tok.value, tok.is_secure) == ("tok", SECRET, True)


@pytest.mark.parametrize("fmt", [{}, {"cookies": None}, {"cookies": "a=b; Path=/"}])
def test_none_or_one_for_no_site_is_none(fmt):
    assert cookies_of_format(fmt) == ()


def test_streamlinks_session_gives_its_own_and_takes_them_back():
    session, other = (Streamlink(plugins_builtin=False) for _ in range(2))
    session.http.cookies.set("a", "b", domain="cdn.example", path="/")

    put_cookies(other, cookies_of_session(session))

    assert other.http.cookies.get("a", domain="cdn.example") == "b"


def test_unscoped_or_expired_plugin_cookies_are_not_relayed():
    session = Streamlink(plugins_builtin=False)
    session.http.cookies.set("global", SECRET)
    session.http.cookies.set("expired", SECRET, domain="cdn.example", expires=1)
    assert cookies_of_session(session) == ()


def test_one_the_user_has_stored_is_left_to_the_store(stored):
    """Else it would go on being sent once deleted."""

    stored.set("k", "v", domain="cdn.example", path="/x")

    assert [cookie.name for cookie in cookies_of_format({"cookies": SAID})] == ["tok"]


def test_a_value_is_never_printed():
    opts = Opts("site", HashableDict({}), cookies_of_format({"cookies": SAID}))
    stream = Stream("https://cdn.example/v", "http", session=opts)

    assert SECRET not in f"{stream!r} {stream} {opts}"
    # told apart by it all the same
    assert opts != Opts("site", HashableDict({}), ())


@pytest.mark.parametrize(("said", "protocol"), [(SAID, "dash_proxy"), ("", "direct")])
def test_a_manifest_that_needs_them_is_relayed(monkeypatch, said, protocol):
    monkeypatch.setattr(resolver_yt_dlp, "needs_relay", lambda _url: False)
    fmt = {"url": "https://cdn.example/x/v.mpd", "cookies": said}

    assert resolver_yt_dlp._manifest_protocol(fmt) == protocol


def test_the_host_is_given_them(monkeypatch):
    asked = []

    class _Host(BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.headers.get("Cookie"))
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, *args): ...

    monkeypatch.setattr(proxy_session, "configure_session", lambda _s: None)
    host = ThreadingHTTPServer(("127.0.0.1", 0), _Host)
    proxy = StreamProxyServer(("127.0.0.1", 0), ProxyRequestHandler)

    for server in (host, proxy):
        threading.Thread(target=server.serve_forever, daemon=True).start()

    cookies = (
        StreamCookie("mine", "1", "127.0.0.1"),
        StreamCookie("elses", "2", "other.example"),
    )
    url = proxy.add_stream(
        Stream(
            f"http://127.0.0.1:{host.server_port}/v.mp4",
            "http",
            session=Opts("site", HashableDict({}), cookies),
        )
    )

    assert requests.get(url, timeout=10).content == b"ok"
    assert asked == ["mine=1"]

    for server in (host, proxy):
        server.shutdown()
        server.server_close()


@pytest.mark.parametrize("kind", ["cookie", "header"])
def test_a_renewed_stream_is_fetched_with_its_new_token(monkeypatch, kind):
    """Asked for with the old one, it was refused again."""

    class _Host(BaseHTTPRequestHandler):
        def do_GET(self):
            sent = f"{self.headers.get('Cookie')} {self.headers.get('X-Token')}"
            is_let_in = "new" in sent and self.path == "/new"
            self.send_response(200 if is_let_in else 403)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, *args): ...

    host = ThreadingHTTPServer(("127.0.0.1", 0), _Host)

    def _stream(token):
        opts = (
            Opts("site", HashableDict({}), (StreamCookie("t", token, "127.0.0.1"),))
            if kind == "cookie"
            else Opts("site", HashableDict({"X-Token": token}))
        )
        return Stream(
            f"http://127.0.0.1:{host.server_port}/{token}",
            "http",
            session=opts,
            origin=StreamOrigin("https://site.example/", "720p"),
        )

    monkeypatch.setattr(proxy_session, "configure_session", lambda _s: None)
    proxy = StreamProxyServer(
        ("127.0.0.1", 0),
        ProxyRequestHandler,
        resolve_source=lambda _url, headers=None: SimpleNamespace(
            streams=Streams({"720p": _stream("new")})
        ),
    )
    for server in (host, proxy):
        threading.Thread(target=server.serve_forever, daemon=True).start()

    assert requests.get(proxy.add_stream(_stream("old")), timeout=10).status_code == 200

    for server in (host, proxy):
        server.shutdown()
        server.server_close()
