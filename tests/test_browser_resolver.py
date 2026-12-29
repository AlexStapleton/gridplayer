"""Discovery is opt-in and independent of a local Playwright installation."""

import asyncio
import gc
import sys
import threading
import weakref
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from gridplayer.models.stream import Streams
from gridplayer.params.static import BrowserMedia, URLResolver
from gridplayer.utils.list_progress import ReadingStopped, Throttled
from gridplayer.utils.url_resolve import resolver_browser as browser
from gridplayer.utils.url_resolve import resolver_streamlink, url_resolve
from gridplayer.utils.url_resolve.static import NoResolverPlugin, ResolvedVideo

PAGE = "https://example.org/watch"
MEDIA = "https://cdn.example.org/live.m3u8?signature=abc"


def _rules(mocker, rule):
    settings = mocker.patch.object(url_resolve, "Settings").return_value
    patterns = Mock()
    patterns.get_resolver.return_value = rule
    settings.get.side_effect = {
        "streaming/resolver_patterns": patterns,
        "streaming/resolver_priority": URLResolver.DIRECT,
    }.__getitem__


def test_never_a_default(mocker):
    _rules(mocker, None)
    assert URLResolver.BROWSER not in url_resolve._get_resolvers(PAGE)


def test_absent_dependency_falls_back_to_prior_priority(mocker, monkeypatch):
    _rules(mocker, URLResolver.BROWSER)
    monkeypatch.setitem(sys.modules, "playwright.async_api", None)
    direct = mocker.patch.object(browser.DirectResolver, "resolve")
    names = []
    assert (
        url_resolve.resolve_url(PAGE, on_resolver=names.append) == direct.return_value
    )
    assert names == ["Playwright", ""]


@pytest.mark.parametrize(
    "url",
    [
        "file:///tmp/media",
        "blob:https://example.org/a",
        "http://u:p@example.org",
        "rtsp://example.org",
    ],
)
def test_web_pages_only(url):
    assert not browser.BrowserResolver.is_able_to_handle(url)


def _response(url, mime, status=True):
    return SimpleNamespace(
        url=url,
        ok=status,
        headers={"content-type": mime},
        request=SimpleNamespace(
            method="GET",
            resource_type="media",
            headers={
                "cookie": "private",
                "authorization": "private",
                "referer": PAGE,
                "user-agent": "test",
            },
        ),
    )


@pytest.mark.parametrize(
    ("preference", "expected"),
    [
        (BrowserMedia.AUTO, "dash"),
        (BrowserMedia.DASH, "dash"),
        (BrowserMedia.HLS, "hls"),
        (BrowserMedia.FILE, "file"),
    ],
)
def test_preference_deduplication_and_scoped_headers(preference, expected):
    page = Mock()
    context = Mock(new_page=AsyncMock(return_value=page))
    chromium = Mock(new_context=AsyncMock(return_value=context))

    async def navigate(*args, **kwargs):
        seen = page.on.call_args.args[1]
        seen(_response(PAGE, "video/webm"))
        seen(_response(PAGE + "/video.mpd", "application/dash+xml"))
        seen(_response(MEDIA, "text/html"))
        seen(_response(MEDIA, "application/octet-stream"))
        seen(_response(MEDIA, "application/vnd.apple.mpegurl"))

    page.goto = navigate
    results = asyncio.run(
        browser._observe(chromium, PAGE, Mock(user_agent=""), Mock(), preference)
    )
    assert len(results) == 3
    assert results[0][1][0] == expected
    assert (MEDIA, ("hls", {"referer": PAGE, "user-agent": "test"})) in results


@pytest.mark.parametrize(
    ("suffix", "mime", "ok", "expected"),
    [
        ("/live", "application/dash+xml; charset=utf-8", True, "dash"),
        ("/seg.m4s", "video/mp4", True, None),
        ("/movie", "video/mp4", True, "file"),
        ("/live.m3u8", "application/vnd.apple.mpegurl", False, None),
        ("/live.m3u8", "text/html", True, None),
    ],
)
def test_response_filter(suffix, mime, ok, expected):
    assert browser._kind(_response(PAGE + suffix, mime, ok)) == expected


def test_direct_media_retains_request_headers_in_proxy(mocker):
    headers = {"referer": PAGE}
    mocker.patch.object(browser, "_discover", return_value=[(MEDIA, ("file", headers))])
    mocker.patch(
        "gridplayer.utils.url_resolve.resolver_base.is_http_live_stream",
        return_value=False,
    )
    video = browser.BrowserResolver(PAGE).resolve()
    assert video.title == PAGE
    assert video.streams["generic"].protocol == "http"
    assert video.streams["generic"].session.session_headers == headers


def test_delegate_without_recursing(mocker):
    mocker.patch.object(browser, "_discover", return_value=[(MEDIA, ("hls", {}))])
    probe = mocker.patch.object(
        browser.StreamlinkResolver, "is_able_to_handle", return_value=True
    )
    mocker.patch.object(
        browser.StreamlinkResolver, "resolve", side_effect=NoResolverPlugin
    )
    yt = mocker.patch.object(browser, "YoutubeDLResolver")
    video = ResolvedVideo("media", True, Streams(), duration_ms=123)
    yt.return_value.resolve.return_value = video
    result = browser.BrowserResolver(PAGE).resolve()
    assert result.is_live
    assert result.streams is video.streams
    assert result.duration_ms == 123
    yt.assert_called_once_with(MEDIA, headers={}, progress=None)
    probe.assert_not_called()


def test_stop_before_launch(mocker):
    stop = threading.Event()
    stop.set()
    launch = mocker.patch.object(browser, "_discover")
    with pytest.raises(ReadingStopped):
        browser.BrowserResolver(PAGE, progress=Throttled(Mock(), stop)).resolve()
    launch.assert_not_called()


def test_failure_releases_browser_slot(mocker):
    mocker.patch.object(browser, "_discover", side_effect=NoResolverPlugin)
    with pytest.raises(NoResolverPlugin):
        browser.BrowserResolver(PAGE).resolve()
    assert browser._slot.acquire(blocking=False)
    browser._slot.release()


@pytest.mark.parametrize("failure", [TimeoutError, ReadingStopped])
def test_browser_closed_even_when_interrupted(mocker, monkeypatch, failure):
    driver = AsyncMock()
    chromium = AsyncMock()
    driver.chromium.launch.return_value = chromium
    manager = AsyncMock()
    manager.__aenter__.return_value = driver
    api = SimpleNamespace(Error=RuntimeError, async_playwright=lambda: manager)
    monkeypatch.setitem(sys.modules, "playwright.async_api", api)
    mocker.patch.object(
        browser, "network_opts", return_value=Mock(proxy="", use_env=True)
    )
    mocker.patch.object(browser, "_observe", side_effect=failure)
    expected = ReadingStopped if failure is ReadingStopped else NoResolverPlugin
    with pytest.raises(expected):
        browser.BrowserResolver(PAGE).resolve()
    chromium.__aexit__.assert_awaited_once()
    manager.__aexit__.assert_awaited_once()
    assert driver.chromium.launch.call_args.kwargs["chromium_sandbox"] is True


def test_close_during_hung_navigation_cancels_the_request():
    stopped = threading.Event()
    cancelled = threading.Event()

    async def hang(*args, **kwargs):
        stopped.set()
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    page = Mock(goto=hang)
    context = Mock(new_page=AsyncMock(return_value=page))
    chromium = Mock(new_context=AsyncMock(return_value=context))
    progress = Throttled(Mock(), stopped)
    with pytest.raises(ReadingStopped):
        asyncio.run(
            asyncio.wait_for(
                browser._observe(
                    chromium, PAGE, Mock(user_agent=""), progress.check_stopped
                ),
                timeout=2,
            )
        )
    assert cancelled.is_set()


def test_closed_tile_does_not_launch_after_waiting_for_browser(mocker):
    stop = threading.Event()
    slot = mocker.patch.object(browser, "_slot")

    def busy(timeout):
        stop.set()
        return False

    slot.acquire.side_effect = busy
    launch = mocker.patch.object(browser, "_discover")
    with pytest.raises(ReadingStopped):
        browser.BrowserResolver(PAGE, progress=Throttled(Mock(), stop)).resolve()
    launch.assert_not_called()
    slot.release.assert_not_called()


def test_explicit_feed_survives_new_signature_and_order(mocker):
    other = "https://cdn.example.org/other.mpd"
    first = (MEDIA, ("dash", {}))
    second = (other, ("dash", {}))
    renewed = (MEDIA.replace("abc", "xyz"), ("dash", {}))
    mocker.patch.object(
        browser, "_discover", side_effect=[[first, second], [second, renewed], [second]]
    )
    yt = mocker.patch.object(browser, "YoutubeDLResolver")
    yt.return_value.resolve.return_value = ResolvedVideo("media", True, Streams())
    resolver = browser.BrowserResolver(PAGE)
    initial = resolver.resolve()
    assert len(initial.browser_feeds) == 2
    assert "signature" not in repr(initial.browser_feeds)
    assert resolver.resolve(initial.browser_feed).browser_feeds == initial.browser_feeds
    assert yt.call_args.args[0] == renewed[0]
    with pytest.raises(browser.FeedUnavailable):
        resolver.resolve(initial.browser_feed)
    assert yt.call_count == 2


def test_failed_edge_launch_can_be_retried(mocker, monkeypatch):
    driver = AsyncMock()
    driver.chromium.launch.side_effect = [RuntimeError, AsyncMock()]
    manager = AsyncMock()
    manager.__aenter__.return_value = driver
    api = SimpleNamespace(Error=RuntimeError, async_playwright=lambda: manager)
    monkeypatch.setitem(sys.modules, "playwright.async_api", api)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.delenv("GP_CHROMIUM_PATH", raising=False)
    mocker.patch.object(
        browser, "network_opts", return_value=Mock(proxy="", use_env=True)
    )
    mocker.patch.object(browser, "_observe", return_value=[])
    with pytest.raises(NoResolverPlugin):
        asyncio.run(browser._discover(PAGE, Mock()))
    assert driver.chromium.launch.call_args.kwargs["channel"] == "msedge"
    monkeypatch.setenv("GP_CHROMIUM_PATH", "browser.exe")
    assert asyncio.run(browser._discover(PAGE, Mock())) == []
    assert "channel" not in driver.chromium.launch.call_args.kwargs
    assert manager.__aexit__.await_count == 2


@pytest.mark.parametrize("rule", [URLResolver.BROWSER, None])
def test_explicit_feed_never_falls_back_to_another_page_resolver(mocker, rule):
    _rules(mocker, rule)
    mocker.patch.object(browser, "_discover", side_effect=NoResolverPlugin)
    direct = mocker.patch.object(browser.DirectResolver, "resolve")
    errors = []
    worker = url_resolve.VideoURLResolverWorker()
    worker.failed.connect(errors.append)
    worker.resolve(PAGE, browser_feed="missing")
    direct.assert_not_called()
    assert len(errors) == 1
    assert not errors[0].is_retryable
    assert "Browser Feed" in errors[0].about


@pytest.mark.parametrize("choice", list(URLResolver))
def test_one_time_retry_only_calls_selected_resolver(choice, mocker):
    fake = mocker.Mock(side_effect=NoResolverPlugin)
    if choice == URLResolver.BROWSER:
        mocker.patch.object(browser.BrowserResolver, "resolve", fake)
    else:
        mocker.patch.object(url_resolve._resolver_map()[choice], "resolve", fake)
    automatic = mocker.patch.object(url_resolve, "_pick_resolvers")
    names = []
    assert (
        url_resolve.resolve_url(PAGE, forced=choice, on_resolver=names.append) is None
    )
    automatic.assert_not_called()
    fake.assert_called_once()
    assert names == [url_resolve.RESOLVER_NAMES.get(choice, "")]


def test_browser_failure_is_kept_through_direct_fallback(mocker, monkeypatch):
    _rules(mocker, URLResolver.BROWSER)
    monkeypatch.setitem(sys.modules, "playwright.async_api", None)
    direct = mocker.patch.object(browser.DirectResolver, "resolve")
    failures = []
    assert (
        url_resolve.resolve_url(PAGE, on_fallback=failures.append)
        == direct.return_value
    )
    assert failures == ["Playwright unavailable"]


def test_already_loaded_file_metadata_is_scoped_to_observed_media(monkeypatch):
    monkeypatch.setitem(
        sys.modules, "playwright.async_api", SimpleNamespace(Error=RuntimeError)
    )
    page = Mock(
        evaluate=AsyncMock(
            return_value=[
                [MEDIA, 720, 12, 2],
                [PAGE, 1080, 600, 1],
                ["other", 12, 0, 1],
            ]
        )
    )
    details = {}
    asyncio.run(
        browser._read_file_details(
            page, {MEDIA: ("file", {}), PAGE: ("hls", {})}, details
        )
    )
    assert list(details) == [MEDIA]
    assert details[MEDIA].preview
    assert details[MEDIA].heights == (720,)
    assert details[MEDIA].audio_count == 2


def test_auto_retains_only_untried_candidates_within_three_attempts(mocker):
    candidates = [(f"https://example.org/{i}.mpd", ("dash", {})) for i in range(5)]
    mocker.patch.object(browser, "_discover", return_value=candidates)
    yt = mocker.patch.object(browser, "YoutubeDLResolver")
    yt.return_value.resolve.side_effect = [
        NoResolverPlugin,
        ResolvedVideo("ok", True, Streams()),
    ]
    result = browser.BrowserResolver(PAGE).resolve()
    assert len(result.browser_feeds) == 5
    assert result.browser_alternates == (browser._feed_id(candidates[2][0], "dash"),)


def test_hls_match_releases_short_lived_streamlink_sessions(monkeypatch):
    sessions = []
    factory = resolver_streamlink.session_with_plugins

    def track_session():
        session = factory()
        sessions.append(weakref.ref(session))
        return session

    monkeypatch.setattr(resolver_streamlink, "session_with_plugins", track_session)
    monkeypatch.setattr(resolver_streamlink, "configure_session", lambda _: None)
    resolver = browser.StreamlinkResolver
    assert resolver.is_able_to_handle(MEDIA)
    assert not sessions  # No preliminary network lookup.
    assert resolver(MEDIA)._plugin.module == "hls"
    gc.collect()
    assert len(sessions) == 1
    assert all(ref() is None for ref in sessions)


def test_unmatched_streamlink_url_preserves_redirect_resolution(mocker):
    session = mocker.Mock()
    session.plugins.match_url.return_value = None
    session.resolve_url.return_value = ("hls", object, MEDIA)
    assert resolver_streamlink._lookup(session, PAGE) == ("hls", object, MEDIA)
    session.resolve_url.assert_called_once_with(PAGE)


def test_delayed_player_after_preview(monkeypatch):
    page = Mock()
    context = Mock(new_page=AsyncMock(return_value=page))
    chromium = Mock(new_context=AsyncMock(return_value=context))
    ticks = 0

    async def navigate(*args, **kwargs):
        page.on.call_args.args[1](_response(PAGE + "/preview.m3u8", "audio/mpegurl"))

    async def tick(seconds):
        nonlocal ticks
        ticks += 1
        if ticks == 12:
            page.on.call_args.args[1](_response(MEDIA, "audio/mpegurl"))

    page.goto = navigate
    monkeypatch.setattr(asyncio, "sleep", tick)
    results = asyncio.run(browser._observe(chromium, PAGE, Mock(user_agent=""), Mock()))
    assert results[0][0] == MEDIA
    assert ticks < 30


@pytest.mark.parametrize(
    ("status", "frames", "reason"),
    [
        (403, 1, "Page access denied"),
        (404, 1, "Page HTTP error"),
        (200, 1, "No media found"),
        (200, 2, "No media in frames"),
    ],
)
def test_discovery_reports_page_and_frame_failures(monkeypatch, status, frames, reason):
    import json

    from gridplayer.dialogs.playback_stats import safe_report

    page = Mock(
        frames=[Mock()] * frames,
        goto=AsyncMock(return_value=Mock(status=status)),
    )
    context = Mock(new_page=AsyncMock(return_value=page))
    chromium = Mock(new_context=AsyncMock(return_value=context))
    monkeypatch.setattr(browser, "DISCOVERY_SECONDS", 0.5)
    with pytest.raises(NoResolverPlugin) as exc:
        asyncio.run(browser._observe(chromium, PAGE, Mock(user_agent=""), Mock()))
    assert str(exc.value) == reason
    assert json.loads(safe_report({"fallback": reason, "url": MEDIA})) == {
        "fallback": reason,
        "attempts": [],
    }


def test_visible_browser_only_on_explicit_interactive_retry(mocker, monkeypatch):
    driver = AsyncMock()
    manager = AsyncMock()
    manager.__aenter__.return_value = driver
    monkeypatch.setitem(
        sys.modules,
        "playwright.async_api",
        SimpleNamespace(Error=RuntimeError, async_playwright=lambda: manager),
    )
    mocker.patch.object(
        browser, "network_opts", return_value=Mock(proxy="", use_env=True)
    )
    mocker.patch.object(browser, "_observe", return_value=[])
    worker = url_resolve.VideoURLResolverWorker()
    worker.resolve(PAGE, forced=URLResolver.BROWSER, interactive=True)
    assert driver.chromium.launch.call_args.kwargs["headless"] is False
    url_resolve.resolve_url(PAGE, forced=URLResolver.BROWSER)
    assert driver.chromium.launch.call_args.kwargs["headless"] is True
    assert manager.__aexit__.await_count == 2


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://ads.doubleclick.net/pre.mp4", None),
        ("https://r.googlevideo.com/videoplayback?source=yt_ads", None),
        ("https://r.googlevideo.com/source/yt_ads/video.mp4", None),
        ("https://r.googlevideo.com/videoplayback?source=youtube&sig=yt_ads", "file"),
        ("https://notdoubleclick.net/movie.mp4", "file"),
        ("https://doubleclick.net.example.org/movie.mp4?source=yt_ads", "file"),
    ],
)
def test_discovery_excludes_ad_media_only_on_known_hosts(url, expected):
    assert browser._kind(_response(url, "video/mp4")) == expected
