"""Compare one resolved YouTube file through two isolated HTTP sessions."""

from contextlib import closing
from dataclasses import dataclass, field
from http.client import HTTPConnection, HTTPException
from threading import Thread
from time import monotonic
from urllib.parse import urlsplit

from streamlink import Streamlink

from gridplayer.models.stream import HashableDict, Stream, StreamSessionOpts
from gridplayer.utils.network import fetch_capped
from gridplayer.utils.stream_proxy.server import ProxyRequestHandler, StreamProxyServer
from gridplayer.utils.url_resolve.site_cookies import format_cookies, put_cookies

SAMPLE_BYTES = 64 * 1024
_RANGE = f"bytes=0-{SAMPLE_BYTES - 1}"


@dataclass(frozen=True)
class Sample:
    status: int | None
    data: bytes = field(repr=False)
    elapsed_ms: int
    error: str = ""

    @property
    def ok(self):
        return self.status in {200, 206} and bool(self.data)


def _measure(fetch, *args):
    start = monotonic()
    try:
        status, data = fetch(*args)
    except (OSError, HTTPException, ValueError) as exc:
        # HTTP exception text may include a signed media URL.
        return Sample(
            None, b"", round((monotonic() - start) * 1000), type(exc).__name__
        )
    return Sample(status, data, round((monotonic() - start) * 1000))


def _direct(stream, setup):
    session = Streamlink(plugins_builtin=False)
    with closing(session.http):
        setup(session)
        put_cookies(session, stream.session.cookies)
        return fetch_capped(
            session,
            stream.url,
            limit=SAMPLE_BYTES,
            headers={**stream.session.session_headers, "Range": _RANGE},
        )


class _ProbeHandler(ProxyRequestHandler):
    def do_GET(self):
        if self.path != self.server.probe_path:
            self.send_error(404)
            return
        super().do_GET()

    def _wait_to_retry(self, failure, stream_id, stored):
        # Compare the first response only, never renew or change the URL.
        return False


def _proxied(stream, setup):
    with StreamProxyServer(
        ("127.0.0.1", 0), _ProbeHandler, session_setup=setup
    ) as server:
        url = server.register_stream(stream)
        server.probe_path = "/?" + urlsplit(url).query
        worker = Thread(
            target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True
        )
        worker.start()
        try:
            # A loopback GET must never inherit proxy settings or credentials.
            with closing(HTTPConnection(*server.server_address, timeout=25)) as client:
                client.request("GET", server.probe_path, headers={"Range": _RANGE})
                with client.getresponse() as response:
                    return response.status, response.read(SAMPLE_BYTES)
        finally:
            server.shutdown()
            worker.join()
            server.release_stream(url)


def compare_samples(fmt, setup):
    options = StreamSessionOpts(
        "youtube", HashableDict(fmt.get("http_headers") or {}), format_cookies(fmt)
    )
    # Store the source under a stream id. A closed Range keeps both legs
    # bounded even when playback normally requests an open-ended file.
    stream = Stream(fmt["url"], "http", session=options, piece_size=SAMPLE_BYTES)
    direct = _measure(_direct, stream, setup)
    if direct.status == 429:
        return direct, None
    return direct, _measure(_proxied, stream, setup)
