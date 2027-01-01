"""The proxy renewing stream URLs that the service stopped honouring."""

import re
from urllib.parse import parse_qsl, urlparse

import pytest
import requests

from gridplayer.models.stream import (
    HashableDict,
    Stream,
    StreamFragment,
    StreamOrigin,
    Streams,
    StreamSessionOpts,
)
from gridplayer.utils.stream_proxy.fragments import fragment_url
from gridplayer.utils.stream_proxy.server import (
    ProxyRequestHandler,
    StreamProxyServer,
    _pick_stream,
)
from gridplayer.utils.url_resolve.static import ResolvedVideo
from tests.support.net import cdn_server, url_of

SESSION = StreamSessionOpts(service="test", session_headers=HashableDict({}))

PAGE_URL = "http://source/page"


@pytest.fixture
def upstream(serving):
    return serving(cdn_server())


@pytest.fixture
def proxy(serving):
    def make_proxy(resolve_source=None):
        return serving(
            StreamProxyServer(
                ("127.0.0.1", 0), ProxyRequestHandler, resolve_source=resolve_source
            )
        )

    return make_proxy


def _query(url):
    return dict(parse_qsl(urlparse(url).query))


def _dash_stream(url, quality="best", origin=True):
    return Stream(
        url="http://source/manifest.mpd",
        protocol="dash",
        session=SESSION,
        fragments=(StreamFragment(url=url, duration=4),),
        origin=StreamOrigin(url=PAGE_URL, quality=quality) if origin else None,
    )


def _resolver(upstream, path, calls=None):
    """Stands in for the URL resolver, handing back a stream on ``path``."""

    def resolve_source(url, headers=None):
        if calls is not None:
            calls.append(url)

        fresh = _dash_stream(url_of(upstream, path))

        return ResolvedVideo(title="t", is_live=False, streams=Streams({"best": fresh}))

    return resolve_source


def test_a_fragment_that_expired_is_served_from_a_renewed_url(upstream, proxy):
    upstream.replies = {
        "/old/0.m4s": (403, b"expired"),
        "/new/0.m4s": (200, b"fresh segment"),
    }

    resolved = []

    server = proxy(_resolver(upstream, "/new/0.m4s", resolved))
    stream = _dash_stream(url_of(upstream, "/old/0.m4s"))

    response = requests.get(server.add_stream(stream, fragment="0"), timeout=10)

    assert response.status_code == 200
    assert response.content == b"fresh segment"
    assert resolved == [PAGE_URL]
    assert upstream.requested == ["/old/0.m4s", "/new/0.m4s"]


def test_a_renewed_stream_keeps_the_id_its_playlist_points_at(upstream, proxy):
    upstream.replies = {
        "/old/0.m4s": (403, b"expired"),
        "/new/0.m4s": (200, b"fresh segment"),
    }

    server = proxy(_resolver(upstream, "/new/0.m4s"))
    stream = _dash_stream(url_of(upstream, "/old/0.m4s"))

    proxy_url = server.add_stream(stream, fragment="0")
    stream_id = _query(proxy_url)["stream_id"]

    requests.get(proxy_url, timeout=10)

    assert server.get_stream(stream_id).fragments[0].url.endswith("/new/0.m4s")


def test_one_burst_of_expired_fragments_resolves_the_source_once(upstream, proxy):
    upstream.replies = {
        "/old/0.m4s": (403, b"expired"),
        "/new/0.m4s": (200, b"fresh segment"),
    }

    resolved = []

    server = proxy(_resolver(upstream, "/new/0.m4s", resolved))

    for _ in range(3):
        stream = _dash_stream(url_of(upstream, "/old/0.m4s"))
        response = requests.get(server.add_stream(stream, fragment="0"), timeout=10)
        assert response.status_code == 200

    assert resolved == [PAGE_URL]


def test_a_stream_nobody_can_renew_relays_the_refusal(upstream, proxy):
    upstream.replies = {"/old/0.m4s": (403, b"expired")}

    server = proxy(None)
    stream = _dash_stream(url_of(upstream, "/old/0.m4s"))

    response = requests.get(server.add_stream(stream, fragment="0"), timeout=10)

    assert response.status_code == 403
    assert upstream.requested == ["/old/0.m4s"]


def test_a_source_that_cannot_be_resolved_again_relays_the_refusal(upstream, proxy):
    upstream.replies = {"/old/0.m4s": (403, b"expired")}

    def resolve_source(url, headers=None):
        raise RuntimeError("no network")

    server = proxy(resolve_source)
    stream = _dash_stream(url_of(upstream, "/old/0.m4s"))

    response = requests.get(server.add_stream(stream, fragment="0"), timeout=10)

    assert response.status_code == 403


def test_a_fragment_the_stream_does_not_have_is_not_found(upstream, proxy):
    server = proxy(None)
    stream = _dash_stream(url_of(upstream, "/old/0.m4s"))

    response = requests.get(server.add_stream(stream, fragment="7"), timeout=10)

    assert response.status_code == 404


def test_a_dash_playlist_serves_the_fragments_it_points_at(upstream, proxy):
    """The whole chain, from the playlist VLC asks for to the segments in it."""

    upstream.replies = {
        "/init.m4s": (200, b"init"),
        "/0.m4s": (200, b"zero"),
        "/1.m4s": (200, b"one"),
    }

    server = proxy(None)
    stream = Stream(
        url="http://source/manifest.mpd",
        protocol="dash",
        session=SESSION,
        init_fragment=StreamFragment(url=url_of(upstream, "/init.m4s")),
        fragments=(
            StreamFragment(url=url_of(upstream, "/0.m4s"), duration=4),
            StreamFragment(url=url_of(upstream, "/1.m4s"), duration=4),
        ),
    )

    playlist = requests.get(server.add_stream(stream), timeout=10).text

    init_url = re.search(r'#EXT-X-MAP:URI="([^"]+)"', playlist).group(1)
    segment_urls = [line for line in playlist.splitlines() if line.startswith("http")]

    assert requests.get(init_url, timeout=10).content == b"init"
    assert [requests.get(url, timeout=10).content for url in segment_urls] == [
        b"zero",
        b"one",
    ]


def test_a_request_that_names_no_stream_is_a_bad_request(proxy):
    server = proxy(None)

    plain = Stream(url="http://host/video", protocol="http", session=SESSION)
    session_id = _query(server.add_stream(plain))["session_id"]

    response = requests.get(f"{server.base_url}/?session_id={session_id}", timeout=10)

    assert response.status_code == 400


def test_a_request_for_a_stream_nobody_added_is_not_found(proxy):
    server = proxy(None)

    plain = Stream(url="http://host/video", protocol="http", session=SESSION)
    session_id = _query(server.add_stream(plain))["session_id"]

    response = requests.get(
        f"{server.base_url}/?session_id={session_id}&stream_id=nope", timeout=10
    )

    assert response.status_code == 404


def test_a_stream_that_can_be_renewed_is_addressed_by_id(proxy):
    server = proxy(None)

    plain = Stream(url="http://host/video", protocol="http", session=SESSION)
    refreshable = Stream(
        url="http://host/video",
        protocol="http",
        session=SESSION,
        origin=StreamOrigin(url=PAGE_URL, quality="best"),
    )

    assert "url=" in server.add_stream(plain)
    assert "stream_id=" in server.add_stream(refreshable)


def test_fragments_are_addressed_by_position():
    stream = Stream(
        url="http://host/video",
        protocol="dash",
        init_fragment=StreamFragment(url="http://host/init"),
        fragments=(
            StreamFragment(url="http://host/0"),
            StreamFragment(url="http://host/1"),
        ),
    )

    assert fragment_url(stream, "self") == "http://host/video"
    assert fragment_url(stream, "init") == "http://host/init"
    assert fragment_url(stream, "1") == "http://host/1"
    assert fragment_url(stream, "2") is None
    assert fragment_url(stream, "-1") is None
    assert fragment_url(stream, "nonsense") is None


def test_a_renewed_video_half_is_not_handed_its_audio_tracks_back():
    audio_tracks = Streams({"high": Stream(url="http://audio", protocol="dash")})
    fresh_streams = Streams(
        {"best": Stream(url="http://video", protocol="dash", audio_tracks=audio_tracks)}
    )

    # what the proxy serves is the video on its own, as the muxed playlist
    # split it out; giving it back its audio tracks would nest one playlist
    # inside another
    served = Stream(
        url="http://video/old",
        protocol="dash",
        origin=StreamOrigin(url=PAGE_URL, quality="best"),
    )

    assert _pick_stream(fresh_streams, served).audio_tracks is None


def test_a_live_dash_manifest_served_as_hls_stays_that_once_renewed():
    fresh_streams = Streams(
        {"best": Stream(url="http://new.mpd", protocol="direct", is_live_dash=True)}
    )

    # the sound's playlist of it, as mpv was handed it
    served = Stream(
        url="http://old.mpd",
        protocol="dash_live",
        is_audio_only=True,
        max_height=720,
        languages_asked="de",
        rendition="audio:de",
        origin=StreamOrigin(url=PAGE_URL, quality="best"),
    )

    renewed = _pick_stream(fresh_streams, served)

    assert renewed.url == "http://new.mpd"
    assert (
        renewed.protocol,
        renewed.is_audio_only,
        renewed.max_height,
        renewed.languages_asked,
        renewed.rendition,
    ) == ("dash_live", True, 720, "de", "audio:de")


def test_a_file_being_read_as_a_file_stays_one_once_renewed(upstream, proxy):
    # a playlist in its place, under the same link, would end the video
    upstream.replies = {
        "/old.mp4": (403, b"expired"),
        "/new.mp4": (200, b"fresh file"),
    }

    def resolve_source(url, headers=None):
        fresh = Stream(
            url=url_of(upstream, "/new.mp4"),
            protocol="http_hls",
            session=SESSION,
        )

        return ResolvedVideo(title="t", is_live=False, streams=Streams({"best": fresh}))

    server = proxy(resolve_source)
    stale = Stream(
        url=url_of(upstream, "/old.mp4"),
        protocol="http",
        session=SESSION,
        origin=StreamOrigin(url=PAGE_URL, quality="best"),
    )

    response = requests.get(server.add_stream(stale), timeout=10)

    assert response.content == b"fresh file"


def test_a_renewed_audio_track_is_found_by_name():
    audio_tracks = Streams(
        {
            "low": Stream(url="http://audio/low", protocol="dash"),
            "high": Stream(url="http://audio/high", protocol="dash"),
        }
    )
    fresh_streams = Streams(
        {"best": Stream(url="http://video", protocol="dash", audio_tracks=audio_tracks)}
    )

    served = Stream(
        url="http://audio/old",
        protocol="dash",
        origin=StreamOrigin(url=PAGE_URL, quality="best", audio_track="low"),
    )

    assert _pick_stream(fresh_streams, served).url == "http://audio/low"


def test_a_renewed_audio_track_that_is_gone_falls_back_to_the_best_one():
    audio_tracks = Streams({"high": Stream(url="http://audio/high", protocol="dash")})
    fresh_streams = Streams(
        {"best": Stream(url="http://video", protocol="dash", audio_tracks=audio_tracks)}
    )

    served = Stream(
        url="http://audio/old",
        protocol="dash",
        origin=StreamOrigin(url=PAGE_URL, quality="best", audio_track="vanished"),
    )

    assert _pick_stream(fresh_streams, served).url == "http://audio/high"


def test_retry_can_reuse_a_temporarily_refused_renewal(upstream, proxy, mocker):
    """A page reload during the cooldown can recover with the first renewal."""
    clock = mocker.patch("gridplayer.utils.stream_proxy.server.time")
    clock.monotonic.return_value = 100
    upstream.replies = dict.fromkeys(("/first", "/renewed", "/retry"), (403, b"wait"))

    def stream(path):
        return Stream(
            url=url_of(upstream, path),
            protocol="http",
            session=SESSION,
            origin=StreamOrigin(PAGE_URL, "1440p"),
        )

    resolved = ResolvedVideo("t", False, Streams({"1440p": stream("/renewed")}))
    resolve = mocker.Mock(return_value=resolved)
    server = proxy(resolve)
    first = requests.get(server.add_stream(stream("/first")), timeout=5)
    assert first.status_code == 403

    clock.monotonic.return_value += 5
    upstream.replies["/renewed"] = (200, b"media")
    retry = requests.get(server.add_stream(stream("/retry")), timeout=5)
    assert retry.content == b"media"
    resolve.assert_called_once()
    assert upstream.requested == ["/first", "/renewed", "/retry", "/renewed"]


@pytest.mark.parametrize("recovering", [("a",), ("b",), ("a", "b", "c")])
def test_three_tiles_share_a_service_but_renew_by_page(upstream, proxy, recovering):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    pages = ("a", "b", "c")
    resolved = []

    def stream(page, attempt):
        return Stream(
            url=url_of(upstream, f"/{page}/{attempt}"),
            protocol="http",
            session=SESSION,
            origin=StreamOrigin(f"{PAGE_URL}/{page}", "1080p"),
        )

    def resolve_source(url, headers=None):
        page = url.rsplit("/", 1)[1]
        resolved.append(page)
        return ResolvedVideo(page, False, Streams({"1080p": stream(page, "renewed")}))

    server = proxy(resolve_source)
    upstream.replies = {
        f"/{page}/{attempt}": (403, b"refused")
        for page in pages
        for attempt in ("first", "retry", "renewed")
    }
    ready = Barrier(len(pages), timeout=5)

    def fetch(page, attempt):
        link = server.add_stream(stream(page, attempt))
        ready.wait()
        response = requests.get(link, timeout=10)
        return response.status_code, response.content

    with ThreadPoolExecutor(max_workers=3) as pool:
        first = list(pool.map(lambda page: fetch(page, "first"), pages))
        assert [status for status, _ in first] == [403, 403, 403]
        for page in recovering:
            upstream.replies[f"/{page}/renewed"] = (200, page.encode())
        retries = list(pool.map(lambda page: fetch(page, "retry"), pages))

    assert sorted(resolved) == sorted(pages)
    for page, (status, body) in zip(pages, retries, strict=True):
        if page in recovering:
            assert (status, body) == (200, page.encode())
        else:
            assert status == 403
