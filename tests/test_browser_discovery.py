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
from gridplayer.utils.url_resolve.static import (
    BadURLException,
    HTMLPageError,
    NoResolverPlugin,
    ResolvedVideo,
)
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
    fallback.assert_called_once_with(PAGE, worker.stop, tile=None)
    native.side_effect = None
    native.return_value = ResolvedVideo("test", False, Streams())
    worker.resolve(PAGE)
    assert fallback.call_count == 1


def test_html_offers_browser_without_repeating_native_resolution(settings, mocker):
    worker = routing.VideoURLResolverWorker()
    failed = []
    worker.failed.connect(failed.append)
    mocker.patch.object(routing, "resolve_url", side_effect=HTMLPageError("HTML"))
    discover = mocker.patch.object(browser, "discover_video")
    worker.resolve(PAGE + "?src=video.m3u8")
    assert not failed[0].is_retryable
    assert "Browse in tile" in failed[0].about
    discover.assert_not_called()


def test_discovery_failure_logs_safe_reason(caplog, mocker):
    worker = routing.VideoURLResolverWorker()
    discover = mocker.patch.object(browser, "discover_video")
    discover.side_effect = browser.DiscoveryError("No compatible media found")
    worker.resolve_browser(PAGE)
    assert "No compatible media found" in caplog.text
    discover.side_effect = RuntimeError("secret-path")
    worker.resolve_browser(PAGE)
    assert "secret-path" not in caplog.text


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
        browser.discover_video(PAGE, stop, tile=None)
    assert closed.is_set()
    assert browser._slot.acquire(blocking=False)
    browser._slot.release()


def test_missing_dependency_is_actionable(monkeypatch):
    monkeypatch.setitem(sys.modules, "playwright.async_api", None)
    with pytest.raises(browser.DiscoveryError, match="Install"):
        browser.discover_video(PAGE, threading.Event(), tile=browser.BrowserSession())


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
        elif self.path.startswith("/declared"):
            self.send(
                200,
                b"""<video></video><input type="url">
                <script>
                document.querySelector("input").value = location.origin + "/live.m3u8";
                fetch("/preview.m3u8").then(() => fetch("/live.m3u8"));
                </script>""",
                Content_Type="text/html",
            )
        elif self.path == "/preloaded-demo":
            self.send(
                200,
                b"""<select onchange="load()"><option selected>Default</option></select>
                <script>
                async function load() {
                    await fetch('/live.m3u8');
                    await fetch('/manifest');
                }
                load();
                </script>""",
                Content_Type="text/html",
            )
        elif self.path == "/preload":
            self.send(
                200,
                b"""<video muted preload="auto" src="/clip.mp4"></video>
                <button onclick="document.querySelector('video').play()">Play</button>""",
                Content_Type="text/html",
            )
        elif self.path == "/interactive":
            self.send(
                200,
                f"""<script>
                    fetch('/preview.m3u8');
                    onmessage = () => fetch('/sibling.m3u8');
                </script>
                <iframe src="{self.server.frame}-interactive"></iframe>""".encode(),
                Content_Type="text/html",
            )
        elif self.path == "/embed-interactive":
            self.send(200, b'<iframe src="/click"></iframe>', Content_Type="text/html")
        elif self.path == "/click":
            self.send(
                200,
                b"""<button onclick="playEvent()">Play</button>
                <script>
                fetch('/preview.m3u8');
                async function playEvent() {
                    top.postMessage('selected', '*');
                    await fetch('/empty.m3u8');
                    await fetch('/live.m3u8');
                    await fetch('/manifest');
                }
                </script>""",
                Content_Type="text/html",
            )
        elif self.path == "/bound.m3u8":
            if self.headers.get("User-Agent") != "GridPlayerTest":
                self.send(403)
                return
            self.send(
                200,
                b"#EXTM3U\n#EXT-X-TARGETDURATION:4\n#EXTINF:4,\nclip.mp4\n#EXT-X-ENDLIST\n",
                Content_Type="application/vnd.apple.mpegurl",
            )
        elif self.path == "/empty.m3u8":
            self.send(
                200,
                b"#EXTM3U\n#EXT-X-ENDLIST\n",
                Content_Type="application/vnd.apple.mpegurl",
            )
        elif self.path == "/html.m3u8":
            self.send(
                200,
                b"<html>unavailable</html>",
                Content_Type="application/vnd.apple.mpegurl",
            )
        elif self.path == "/large.m3u8":
            self.send(
                200,
                b"#EXTM3U\n" + b"#" * 524288,
                Content_Type="application/vnd.apple.mpegurl",
            )
        elif self.path == "/embed":
            self.send(200, b'<iframe src="/player"></iframe>', Content_Type="text/html")
        elif self.path == "/player":
            self.send(
                200,
                b'<script>setTimeout(()=>fetch("/live.m3u8"),100)</script>',
                Content_Type="text/html",
            )
        elif self.path in {"/live.m3u8", "/preview.m3u8", "/sibling.m3u8", "/manifest"}:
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


@pytest.mark.parametrize("path", ["live.m3u8", "manifest"])
def test_handoff_through_streamlink(event_page, path):
    _, media = event_page
    media = media.replace("live.m3u8", path)
    result = browser._handoff(media, "hls")
    assert result.streams.best[1].url == media


@pytest.mark.skipif(not os.getenv("GP_TEST_BROWSER"), reason="Needs Edge or Chromium")
@pytest.mark.parametrize("query", [False, True])
def test_auto_handoff_matches_observed_source(event_page, query):
    root = event_page[0].removesuffix("/watch")
    url = root + "/declared"
    if query:
        url += "?src=" + root + "/preview.m3u8"
    tile = browser.BrowserSession()
    video = browser.discover_video(url, threading.Event(), tile=tile)
    assert tile.finished.is_set()
    assert video.streams.best[1].url == root + (
        "/preview.m3u8" if query else "/live.m3u8"
    )


@pytest.mark.skipif(not os.getenv("GP_TEST_BROWSER"), reason="Needs Edge or Chromium")
def test_nested_browser_discovery(event_page):
    page, media = event_page
    result = browser.discover_video(page, threading.Event(), tile=None)
    assert result.streams.best[1].url == media
    assert result.title == "127.0.0.1"
    assert "Chrome/" in result.streams.best[1].session.session_headers["User-Agent"]


def test_manual_retry_uses_the_worker_once(mocker):
    from tests.support.qt import wait_until

    expected = ResolvedVideo("fixture", False, Streams())
    resolve = mocker.patch.object(browser, "discover_video", return_value=expected)
    resolver = routing.VideoURLResolver()
    videos = []
    resolver.url_resolved.connect(videos.append)
    try:
        tile = resolver.resolve_browser(PAGE)
        wait_until(lambda: bool(videos), timeout=5)
        assert videos == [expected]
        resolve.assert_called_once_with(PAGE, resolver.worker.stop, tile=tile)
    finally:
        resolver.cleanup()


@pytest.mark.parametrize("closed", [False, True])
def test_manual_retry_does_not_leak_to_normal_reload(mocker, closed):
    from tests.support.blocks import opening_part_of

    block = mocker.Mock()
    block.is_closing = block.is_file_let_go = False
    block.video_params.uri = PAGE
    block.video_params.read_as_list = False
    block.ctx.lists.is_waiting.return_value = False
    block.navigation.is_list_file_gone = False
    opening = opening_part_of(block)
    mocker.patch.object(opening, "ensure_driver")
    original = opening.url_resolver
    original.is_closed = closed
    fresh = mocker.Mock(is_closed=False)
    make = mocker.patch.object(opening, "_make_resolver", return_value=fresh)
    block.reload.side_effect = opening.start
    opening.try_browser()
    assert make.call_count == int(closed)
    assert opening.url_resolver is (fresh if closed else original)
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


@pytest.mark.parametrize("invalid", ["empty", "html", "large"])
def test_invalid_browser_playlist_is_rejected(event_page, invalid):
    _, media = event_page
    with pytest.raises(NoResolverPlugin):
        browser._handoff(media.replace("live.m3u8", invalid + ".m3u8"), "hls")


@pytest.mark.skipif(not os.getenv("GP_TEST_BROWSER"), reason="Needs Edge or Chromium")
@pytest.mark.parametrize(
    "action", ["Auto", "2.", "3.", "Cancel", "preload", "demo", "append", "numbered"]
)
def test_interactive_waits_for_selected_frame_and_skips_decoys(
    event_page, mocker, action
):
    from playwright.async_api import async_playwright

    url, media = event_page
    preload = action == "preload"
    url = url.replace("/watch", "/preload" if preload else "/interactive")
    response = "**/clip.mp4" if preload else "**/preview.m3u8"
    if action in {"demo", "append", "numbered"}:
        url = url.replace("/interactive", "/preloaded-demo")
        response = "**/manifest"

    async def choose():
        async with async_playwright() as driver:
            async with await driver.chromium.launch(
                executable_path=os.getenv("GP_CHROMIUM_PATH"),
                channel="msedge"
                if sys.platform == "win32" and not os.getenv("GP_CHROMIUM_PATH")
                else None,
                chromium_sandbox=True,
            ) as client:
                context = await client.new_context()
                page = await context.new_page()
                async with asyncio.timeout(12):
                    tile = browser.BrowserSession()
                    async with page.expect_response(response):
                        watch = asyncio.create_task(
                            browser._watch_page(page, url, tile)
                        )
                    player = page.frame_locator("iframe").frame_locator("iframe")
                    if action in {"demo", "append", "numbered"}:
                        if action == "demo":
                            await page.locator("select").click()
                            await page.keyboard.press("Enter")
                        expected_count = 2
                    else:
                        button = (page if preload else player).get_by_role("button")
                        box = await button.bounding_box()
                        tile.send(
                            "click",
                            (box["x"] + 4) / page.viewport_size["width"],
                            (box["y"] + 4) / page.viewport_size["height"],
                        )
                        if preload:
                            return await watch
                        expected_count = 3
                    while len(tile.labels) != expected_count or not tile.frame:
                        if watch.done():
                            pytest.fail(f"Early handoff: {watch.result()}")
                        await asyncio.sleep(0.05)
                    assert context.pages == [page]
                    assert all("/" not in label for label in tile.labels)
                    if action == "Cancel":
                        watch.cancel()
                        with pytest.raises(asyncio.CancelledError):
                            await watch
                        return None
                    displayed = tile.labels
                    if action in {"append", "numbered"}:
                        # The browser sees another variant before Qt refreshes.
                        await page.evaluate("fetch('/sibling.m3u8')")
                        while len(tile.labels) < 3:
                            await asyncio.sleep(0.02)
                    tile.choice = (
                        displayed,
                        {"2.": 2, "3.": 3, "numbered": 2}.get(action, 0),
                    )
                    return await watch

    found = asyncio.run(choose())
    if action == "Cancel":
        assert found is None
        return
    if preload:
        assert found == {url.replace("/preload", "/clip.mp4"): "file"}
        return
    if action in {"demo", "append", "numbered"}:
        media = url.replace("preloaded-demo", "live.m3u8")
    alternate = media.replace("live.m3u8", "manifest")
    if action in {"3.", "numbered"}:
        media = alternate
    expected = {media}
    if action == "append":
        expected.add(media.replace("live.m3u8", "sibling.m3u8"))
    if action in {"Auto", "demo", "append"}:
        expected.add(alternate)
    if action == "Auto":
        expected.add(media.replace("live.m3u8", "empty.m3u8"))
    assert set(found) == expected
    mocker.patch.object(
        browser, "_discover", return_value=browser._Discovery(found, "GridPlayerTest")
    )
    video = browser.discover_video(
        url, threading.Event(), tile=browser.BrowserSession()
    )
    assert video.streams.best[1].url == media


def test_browser_agent_reaches_hls_and_proxy_session(event_page):
    _, media = event_page
    bound = media.replace("live.m3u8", "bound.m3u8")
    stream = browser._handoff(bound, "hls", "GridPlayerTest").streams.best[1]
    assert stream.url == bound
    assert stream.session.session_headers["User-Agent"] == "GridPlayerTest"


def test_windows_launch_retries_chrome_with_sandbox(monkeypatch, mocker, caplog):
    api = pytest.importorskip("playwright.async_api")
    engine = mocker.Mock()
    launched = object()
    engine.launch = mocker.AsyncMock(
        side_effect=[api.Error("not found: PRIVATE_PATH"), launched]
    )

    async def launch():
        monkeypatch.setattr(browser.sys, "platform", "win32")
        monkeypatch.delenv("GP_CHROMIUM_PATH", raising=False)
        return await browser._launch(engine, interactive=True)

    assert asyncio.run(launch()) is launched
    calls = engine.launch.await_args_list
    assert [call.kwargs["channel"] for call in calls] == ["msedge", "chrome"]
    assert all(
        call.kwargs["chromium_sandbox"] and call.kwargs["headless"] for call in calls
    )
    assert "PRIVATE_PATH" not in caplog.text


def test_configured_browser_does_not_fall_back(monkeypatch, mocker):
    pytest.importorskip("playwright.async_api")
    engine = mocker.Mock()
    engine.launch = mocker.AsyncMock(side_effect=FileNotFoundError())
    monkeypatch.setenv("GP_CHROMIUM_PATH", "missing.exe")
    with pytest.raises(browser.DiscoveryError, match="GP_CHROMIUM_PATH"):
        asyncio.run(browser._launch(engine, interactive=False))
    engine.launch.assert_awaited_once()
    assert engine.launch.await_args.kwargs["executable_path"] == "missing.exe"


def test_driver_failure_is_distinct_from_browser_launch(mocker):
    api = pytest.importorskip("playwright.async_api")
    driver = mocker.patch.object(api, "async_playwright")
    driver.return_value.__aenter__.side_effect = api.Error(
        "Cannot launch Node.js PRIVATE_PATH"
    )
    with pytest.raises(browser.DiscoveryError, match="driver failed") as error:
        asyncio.run(browser._browse(PAGE, browser.BrowserSession()))
    assert "PRIVATE_PATH" not in str(error.value)


@pytest.mark.parametrize("interactive", [False, True])
def test_portable_browser_first_even_without_system_browsers(
    tmp_path, monkeypatch, mocker, interactive
):
    pytest.importorskip("playwright.async_api")
    root = tmp_path / "Portable Apps" / "GridPlayer"
    exe = root / "_internal/browser/chrome.exe"
    exe.parent.mkdir(parents=True)
    exe.touch()
    engine = mocker.Mock()
    engine.launch = mocker.AsyncMock()

    async def launch():
        monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        monkeypatch.setattr(sys, "executable", str(root / "GridPlayer.exe"))
        monkeypatch.delenv("GP_CHROMIUM_PATH", raising=False)
        await browser._launch(engine, interactive)

    asyncio.run(launch())
    engine.launch.assert_awaited_once()
    opts = engine.launch.await_args.kwargs
    assert opts["executable_path"] == str(exe)
    assert opts["channel"] is None
    assert opts["headless"] is True
    assert opts["chromium_sandbox"] is True


@pytest.mark.parametrize("bundled", [None, "broken.exe"])
def test_packaged_check_cannot_fall_back_to_installed_browser(
    monkeypatch, mocker, bundled
):
    pytest.importorskip("playwright.async_api")
    monkeypatch.setenv("GP_CHROMIUM_PATH", "installed.exe")
    mocker.patch.object(browser, "_portable_browser", return_value=bundled)
    engine = mocker.Mock()
    engine.launch = mocker.AsyncMock(side_effect=FileNotFoundError())
    with pytest.raises(browser.DiscoveryError, match="Portable browser"):
        asyncio.run(browser._launch(engine, True, bundled_only=True))
    if bundled:
        engine.launch.assert_awaited_once()
        assert engine.launch.await_args.kwargs["executable_path"] == bundled
    else:
        engine.launch.assert_not_awaited()


def test_browser_tile_stays_inside_loading_overlay(delete_after):
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QPixmap
    from PyQt6.QtTest import QTest

    from gridplayer.widgets.browser_tile import BrowserTile
    from gridplayer.widgets.video_overlay import OverlayBlock, OverlayMode
    from tests.support.qt import wait_until

    overlay = delete_after(OverlayBlock())
    overlay.resize(640, 360)
    overlay.set_mode(OverlayMode.LOADING)
    overlay.show()
    session = browser.BrowserSession()
    overlay.show_browser(session)
    panel = overlay.findChild(BrowserTile)
    assert panel.window() == overlay
    assert panel.isVisible()
    assert not panel.isWindow()
    assert not panel.play.isEnabled()
    overlay.resize(480, 270)
    wait_until(lambda: panel.size() == overlay.size())
    session.labels = ("1. HLS · a.example", "2. HLS · b.example")
    wait_until(panel.play.isEnabled)
    panel.next_source.click()
    panel.next_source.click()
    panel.play.click()
    assert session.choice == (session.labels, 2)
    panel.preview.image = QPixmap(800, 450)
    QTest.mouseClick(panel.preview, Qt.MouseButton.LeftButton)
    command, x, y = session.commands.get_nowait()
    assert command == "click"
    assert abs(x - 0.5) < 0.02
    assert abs(y - 0.5) < 0.02
    session.finished.set()
    wait_until(panel.isHidden)
    assert not panel.timer.isActive()
    overlay.set_mode(OverlayMode.VIDEO)
    overlay.close()


@pytest.mark.skipif(not os.getenv("GP_TEST_BROWSER"), reason="Needs Edge or Chromium")
@pytest.mark.parametrize("cancel", [False, True])
def test_real_worker_preview_inside_overlay(event_page, delete_after, cancel):
    from gridplayer.widgets.browser_tile import BrowserTile
    from gridplayer.widgets.video_overlay import OverlayBlock, OverlayMode
    from tests.support.qt import wait_until

    overlay = delete_after(OverlayBlock())
    overlay.resize(500, 320)
    overlay.set_mode(OverlayMode.LOADING)
    overlay.show()
    resolver = routing.VideoURLResolver()
    videos = []
    resolver.url_resolved.connect(videos.append)
    url = event_page[0].replace("/watch", "/preloaded-demo")
    try:
        session = resolver.resolve_browser(url)
        overlay.show_browser(session)
        panel = overlay.findChild(BrowserTile)
        wait_until(
            lambda: (
                len(session.labels) == 2
                and panel.play.isEnabled()
                and not panel.preview.image.isNull()
            ),
            timeout=20,
        )
        assert panel.isVisible()
        assert panel.window() == overlay
        if cancel:
            overlay.stop_clicked.connect(resolver.cleanup)
            panel.stop.click()
            wait_until(session.finished.is_set, timeout=10)
            assert not videos
        else:
            panel.play.click()
            wait_until(lambda: bool(videos), timeout=12)
            assert videos[0].streams.best[1].url == url.replace(
                "preloaded-demo", "live.m3u8"
            )
        wait_until(panel.isHidden)
        assert not panel.timer.isActive()
    finally:
        resolver.cleanup()
        overlay.close()
