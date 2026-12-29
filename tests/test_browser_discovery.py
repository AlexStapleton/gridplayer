"""No public websites. The optional browser case uses only loopback media."""

import asyncio
import os
import sys
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from gridplayer.models.resolver_patterns import (
    ResolverPattern,
    ResolverPatterns,
    ResolverPatternType,
)
from gridplayer.models.stream import Streams
from gridplayer.params.static import URLResolver
from gridplayer.utils.media_lists.list_progress import ReadingStopped
from gridplayer.utils.url_resolve import resolver_browser as browser
from gridplayer.utils.url_resolve import url_resolve as routing
from gridplayer.utils.url_resolve.static import BadURLException, ResolvedVideo
from tests.support.net import QuietHandler, url_of

PAGE = "https://events.example/watch/game"


def opt_in(settings):
    pattern = ResolverPattern(
        pattern="events.example",
        pattern_type=ResolverPatternType.WILDCARD_HOST,
        resolver=URLResolver.BROWSER,
    )
    settings.set("streaming/resolver_patterns", ResolverPatterns([pattern]))


@pytest.mark.parametrize(
    "url",
    [
        "file:///tmp/page",
        "https://music.youtube.com/watch?v=x",
        "https://youtu.be/test",
        "https://user:pw@host/",
    ],
)
def test_not_a_browser_target(url):
    assert not browser.eligible(url)


@pytest.mark.parametrize(
    ("source", "mime", "resource", "expected"),
    [
        ("live.m3u8?key=1", "application/octet-stream", "fetch", "hls"),
        ("manifest", "application/dash+xml", "xhr", "dash"),
        ("file.mp4", "video/mp4", "media", "file"),
        ("file.mp4", "video/mp4", "fetch", ""),
        ("live.m3u8", "text/html", "fetch", ""),
        ("chunk.m4s", "video/mp4", "media", ""),
    ],
)
def test_media_type(source, mime, resource, expected):
    assert browser._kind(source, mime, resource) == expected


def test_browser_fallback_requires_rule_and_failure(settings, mocker):
    worker = routing.VideoURLResolverWorker()
    native = mocker.patch.object(
        routing, "resolve_url", side_effect=BadURLException("html")
    )
    fallback = mocker.patch.object(
        browser, "discover_video", return_value=ResolvedVideo("test", False, Streams())
    )
    worker.resolve(PAGE)
    fallback.assert_not_called()
    opt_in(settings)
    worker.resolve(PAGE)
    fallback.assert_called_once_with(PAGE, worker.stop, interactive=False)
    native.side_effect = None
    native.return_value = ResolvedVideo("test", False, Streams())
    worker.resolve(PAGE)
    assert fallback.call_count == 1


def test_proxy_resolution_cannot_start_browser(settings, mocker):
    opt_in(settings)
    fallback = mocker.patch.object(browser, "discover_video")
    mocker.patch.object(routing, "_pick_resolvers", return_value=iter(()))
    assert routing.resolve_url(PAGE) is None
    fallback.assert_not_called()


def test_browser_cancel_releases_slot(mocker):
    stop = threading.Event()
    closed = threading.Event()

    async def wait_for_cancel(url, interactive):
        try:
            stop.set()
            await asyncio.Event().wait()
        finally:
            closed.set()

    mocker.patch.object(browser, "_browse", wait_for_cancel)
    with pytest.raises(ReadingStopped):
        browser.discover_video(PAGE, stop, interactive=False)
    assert closed.is_set()
    assert browser._slot.acquire(blocking=False)
    browser._slot.release()


def test_missing_dependency_is_actionable(monkeypatch):
    monkeypatch.setitem(sys.modules, "playwright.async_api", None)
    with pytest.raises(browser.DiscoveryError, match="Install"):
        browser.discover_video(PAGE, threading.Event(), interactive=True)


class EventHandler(QuietHandler):
    def do_GET(self):
        if self.path == "/":
            self.send(200, b'<a href="/watch">Event</a>', Content_Type="text/html")
        elif self.path == "/watch":
            self.send(
                200,
                f'<iframe src="{self.server.frame}"></iframe>'.encode(),
                Content_Type="text/html",
            )
        elif self.path == "/embed":
            self.send(200, b'<iframe src="/player"></iframe>', Content_Type="text/html")
        elif self.path == "/player":
            self.send(
                200,
                b'<script>setTimeout(()=>fetch("/live.m3u8"),100)</script>',
                Content_Type="text/html",
            )
        elif self.path == "/live.m3u8":
            self.send(
                200,
                b"#EXTM3U\n#EXT-X-TARGETDURATION:4\n#EXT-X-MEDIA-SEQUENCE:0\n#EXTINF:4,\nclip.mp4\n#EXT-X-ENDLIST\n",
                Content_Type="application/vnd.apple.mpegurl",
            )
        elif self.path == "/clip.mp4":
            self.send(
                200,
                (Path(__file__).parent / "data/self_check.mp4").read_bytes(),
                Content_Type="video/mp4",
            )
        else:
            self.send(404)


@pytest.fixture
def event_page(serving):
    event = serving(ThreadingHTTPServer(("127.0.0.1", 0), EventHandler))
    player = serving(ThreadingHTTPServer(("127.0.0.1", 0), EventHandler))
    event.frame = url_of(player, "/embed")
    return url_of(event, "/watch"), url_of(player, "/live.m3u8")


def test_handoff_through_streamlink(event_page):
    _, media = event_page
    result = browser._handoff(media, "hls")
    assert result.streams.best[1].url == media


@pytest.mark.skipif(not os.getenv("GP_TEST_BROWSER"), reason="Needs Edge or Chromium")
def test_nested_browser_discovery(event_page):
    page, media = event_page
    result = browser.discover_video(page, threading.Event(), interactive=False)
    assert result.streams.best[1].url == media
    assert result.title == "127.0.0.1"


def test_manual_retry_uses_the_worker_once(mocker):
    from tests.support.qt import wait_until

    expected = ResolvedVideo("fixture", False, Streams())
    resolve = mocker.patch.object(browser, "discover_video", return_value=expected)
    resolver = routing.VideoURLResolver()
    videos = []
    resolver.url_resolved.connect(videos.append)
    try:
        resolver.resolve_browser(PAGE)
        wait_until(lambda: bool(videos), timeout=5)
        assert videos == [expected]
        resolve.assert_called_once_with(PAGE, resolver.worker.stop, interactive=True)
    finally:
        resolver.cleanup()


def test_manual_retry_does_not_leak_to_normal_reload(mocker):
    from tests.support.blocks import opening_part_of

    block = mocker.Mock()
    block.video_params.uri = PAGE
    block.video_params.read_as_list = False
    block.ctx.lists.is_waiting.return_value = False
    block.navigation.is_list_file_gone = False
    opening = opening_part_of(block)
    mocker.patch.object(opening, "ensure_driver")
    block.reload.side_effect = opening.start
    opening.try_browser()
    block.reload()
    opening.url_resolver.resolve_browser.assert_called_once_with(PAGE)
    opening.url_resolver.resolve.assert_called_once_with(PAGE, block.item_headers)


def test_browser_action_only_on_eligible_errors():
    from gridplayer.widgets.video_overlay import OverlayBlock, OverlayMode

    overlay = OverlayBlock()
    overlay.resize(640, 300)
    overlay.set_mode(OverlayMode.ERROR)
    assert overlay.browser_button.isHidden()
    overlay.set_error_actions(has_details=True, can_go_next=False, can_browse=True)
    assert not overlay.browser_button.isHidden()
    overlay.set_mode(OverlayMode.LOADING)
    assert overlay.browser_button.isHidden()
