"""What the proxy keeps for a stream goes once no video plays it."""

import pytest

from gridplayer.models.stream import (
    HashableDict,
    Stream,
    StreamFragment,
    StreamSessionOpts,
)
from gridplayer.utils.stream_proxy import session as proxy_session
from gridplayer.utils.stream_proxy.server import (
    ProxyFailure,
    ProxyRequestHandler,
    StreamProxyServer,
    _parse_request,
)


@pytest.fixture
def proxy(monkeypatch):
    monkeypatch.setattr(proxy_session, "configure_session", lambda _s: None)

    server = StreamProxyServer(("127.0.0.1", 0), ProxyRequestHandler)
    yield server
    server.server_close()


def _stream(name, service="site"):
    return Stream(
        f"https://cdn.example/{name}",
        "dash",
        session=StreamSessionOpts(service, HashableDict({})),
        fragments=(StreamFragment("https://cdn.example/1"),),
    )


def _play(proxy, stream):
    """Handed to a video, which asks for it: a segment handed out in turn."""

    url = proxy.register_stream(stream)

    with proxy.serving(_parse_request(url)):
        proxy.add_stream(_stream(f"{stream.url} part", stream.session.service))
        proxy.add_base("https://cdn.example/base/", stream.session)

    return url


def _kept(proxy):
    return len(proxy._streams), len(proxy._bases), len(proxy._sessions)


def test_all_of_it_goes_with_the_video(proxy):
    url = _play(proxy, _stream("a"))
    proxy.note_failure(_parse_request(url), ProxyFailure.__new__(ProxyFailure))
    assert _kept(proxy) == (2, 1, 1)

    proxy.release_stream(url)

    assert _kept(proxy) == (0, 0, 0)
    assert proxy.failure_of(url) is None
    assert not proxy._playbacks


def test_what_another_plays_stays(proxy):
    first, second = _play(proxy, _stream("a")), _play(proxy, _stream("b"))

    proxy.release_stream(first)

    # the one session both are fetched with too
    assert _kept(proxy) == (2, 1, 1)
    assert proxy.get_stream(_parse_request(second)["stream_id"]) is not None


def test_the_same_one_in_two_cells_stays_until_both_are_gone(proxy):
    first, second = _play(proxy, _stream("a")), _play(proxy, _stream("a"))
    assert first != second
    assert _kept(proxy) == (4, 2, 1)

    proxy.release_stream(first)
    assert _kept(proxy) == (2, 1, 1)

    proxy.release_stream(second)
    assert _kept(proxy) == (0, 0, 0)


def test_opened_again_and_again_nothing_piles_up(proxy):
    before = None

    for n in range(50):
        url = _play(proxy, _stream(f"signed {n}"))
        if before is not None:
            proxy.release_stream(before)
        before = url

    assert _kept(proxy) == (2, 1, 1)


def test_closed_while_it_is_served_nothing_stays(proxy):
    """What the request hands out by then is kept for nobody."""

    url = proxy.register_stream(_stream("a"))

    with proxy.serving(_parse_request(url)):
        proxy.release_stream(url)
        proxy.add_stream(_stream("a part"))
        proxy.add_base("https://cdn.example/base/", _stream("a").session)

    assert _kept(proxy) == (0, 0, 0)
    assert not proxy._playbacks


def test_opened_again_while_it_is_served_it_stays(proxy):
    url = proxy.register_stream(_stream("a"))

    with proxy.serving(_parse_request(url)):
        proxy.release_stream(url)
        reopened = proxy.register_stream(_stream("a"))

    assert proxy.get_stream(_parse_request(url)["stream_id"]) is None
    assert proxy.get_stream(_parse_request(reopened)["stream_id"]) is not None
    proxy.release_stream(reopened)
    assert _kept(proxy) == (0, 0, 0)


def test_players_are_answered_at_once_and_all_together():
    """45 ms a request, and a second for the sixth cell to ask at once."""

    assert ProxyRequestHandler.disable_nagle_algorithm
    assert StreamProxyServer.request_queue_size >= 64
