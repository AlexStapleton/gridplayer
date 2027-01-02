"""Foreground-only discovery. Chromium never supplies frames to the player."""

import asyncio
import logging
import os
import sys
import threading
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from queue import Empty, Full, Queue
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from gridplayer.utils.media_lists.list_progress import ReadingStopped
from gridplayer.utils.net.network import network_opts
from gridplayer.utils.qt import translate
from gridplayer.utils.url_resolve.static import ResolvedVideo

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from playwright.async_api import (
        Browser,
        BrowserType,
        Frame,
        Page,
        Request,
        Response,
    )

_log = logging.getLogger(__name__)
_slot = threading.BoundedSemaphore(1)
_MAX_CANDIDATES = 12
_PATIENCE = 12
_INTERACTIVE = 60


@dataclass(frozen=True)
class _Discovery:
    feeds: dict[str, str]
    user_agent: str


class DiscoveryError(Exception):
    """Only fixed, displayable messages. Browser errors can contain signed URLs."""


def eligible(url: object) -> bool:
    if not isinstance(url, str):
        return False
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").rstrip(".")
        return bool(
            host
            and parts.scheme in {"http", "https"}
            and parts.username is None
            and not any(
                host == site or host.endswith("." + site)
                for site in ("youtube.com", "youtube-nocookie.com", "youtu.be")
            )
        )
    except ValueError:
        return False


def _kind(url: str, mime: str, resource: str) -> str:
    mime = mime.partition(";")[0].strip().lower()
    path = urlsplit(url).path.lower()
    if mime in {"text/html", "application/json"}:
        return ""
    if mime in {
        "application/vnd.apple.mpegurl",
        "application/x-mpegurl",
        "audio/mpegurl",
    } or path.endswith(".m3u8"):
        return "hls"
    if mime == "application/dash+xml" or path.endswith(".mpd"):
        return "dash"
    if (
        resource == "media"
        and path.endswith((".mp4", ".webm"))
        and mime in {"video/mp4", "video/webm"}
    ):
        return "file"
    return ""


# Observe user input in the actual frame. Never click page controls on the
# viewer's behalf. No page content, key values or pointer positions are sent.
_INTERACTION_SCRIPT = """
(() => {
    const choose = e => {
        if (e.isTrusted) void window.gridPlayerChooseFrame();
    };
    window.addEventListener("playing", e => {
        if (e.isTrusted && e.target instanceof HTMLVideoElement)
            void window.gridPlayerPlaying(e.target.currentSrc);
    }, true);
    window.addEventListener("pointerdown", choose, true);
    window.addEventListener("keydown", e => {
        if (e.key === "Enter" || e.key === " ") choose(e);
    }, true);
})();
"""


class BrowserSession:
    """One lookup. Only immutable snapshots cross between Qt and Playwright."""

    def __init__(self) -> None:
        self.frame = b""
        self.labels: tuple[str, ...] = ()
        self.finished = threading.Event()
        self.selecting = threading.Event()
        self.commands: Queue[tuple[str, float, float]] = Queue(maxsize=16)
        self.choice: tuple[tuple[str, ...], int] | None = None

    def send(self, command: str, x: float = 0, y: float = 0) -> None:
        try:
            self.commands.put_nowait((command, x, y))
        except Full:
            pass  # discard excess scroll events rather than block Qt

    async def handle_input(self, page: "Page") -> None:
        try:
            command, x, y = self.commands.get_nowait()
        except Empty:
            return
        size = page.viewport_size
        if size is None:
            return
        if command == "click":
            await page.mouse.click(x * size["width"], y * size["height"])
        elif command == "scroll":
            await page.mouse.move(x * size["width"], size["height"] / 2)
            await page.mouse.wheel(0, y)
        else:
            await page.keyboard.press(command)


def _in_player(frame: "Frame", selected: "Frame") -> bool:
    current: Frame | None = frame
    while current is not None:
        if current == selected:
            return True
        current = current.parent_frame
    return False


async def _observe(
    browser: "Browser", url: str, tile: BrowserSession | None
) -> _Discovery:
    context = await browser.new_context(
        viewport={"width": 800, "height": 450},
        accept_downloads=False,
        service_workers="block",
        user_agent=network_opts().user_agent or None,
    )
    try:
        page = await context.new_page()
        # Read from the blank tab before any third-party scripts can run.
        agent = await page.evaluate("navigator.userAgent")
        return _Discovery(await _watch_page(page, url, tile), agent)
    finally:
        await context.close()


# Compare in the page. Neither form values nor arbitrary query URLs are
# exported. Only already observed main-frame playlists can be selected.
_MATCH_SOURCE = """
sources => {
    if (document.querySelectorAll("video").length !== 1) return -1;
    const declared = new URL(location.href).searchParams.get("src");
    if (declared) return sources.indexOf(declared);
    const controls = document.querySelectorAll(
        'input[type=url], input[type=text], input:not([type]), select'
    );
    const matches = sources.filter(src =>
        Array.from(controls).some(el => el.value === src && el.getClientRects().length)
    );
    return matches.length === 1 ? sources.indexOf(matches[0]) : -1;
}
"""


async def _watch_page(
    page: "Page", url: str, tile: BrowserSession | None
) -> dict[str, str]:
    interactive = tile is not None
    found: dict[str, str] = {}
    selected: Frame | None = None
    observed: dict[tuple[Frame, str], str] = {}
    playing: tuple[Frame, str] | None = None
    pending: set[Request] = set()
    ready = asyncio.Event()

    async def close_popup(popup: "Page") -> None:
        await popup.close()

    def choose(source: dict[str, Any]) -> None:
        nonlocal selected, playing
        playing = None
        selected = source["frame"]
        pending.clear()
        found.clear()
        ready.clear()
        _log.debug("Browser player selected embedded=%s", selected != page.main_frame)

    def video_playing(source: dict[str, Any], src: str) -> None:
        nonlocal playing
        frame = source["frame"]
        if (
            selected is None
            or not _in_player(frame, selected)
            or not isinstance(src, str)
        ):
            return
        # Only reuse media actually observed in this frame. A page-provided
        # string must never become a new native network request.
        playing = (frame, src)
        if playing in observed or src.startswith("blob:"):
            ready.set()

    def request_started(request: "Request") -> None:
        # A slow preview started before the click can finish after the user
        # starts playback. Match the request, not just its response time.
        if selected is not None:
            pending.add(request)

    if interactive:
        page.on("request", request_started)
        page.on("requestfailed", pending.discard)
        page.on("requestfinished", pending.discard)
        await page.expose_binding("gridPlayerChooseFrame", choose)
        await page.expose_binding("gridPlayerPlaying", video_playing)
        await page.add_init_script(_INTERACTION_SCRIPT)

    def response_seen(response: "Response") -> None:
        if (
            len(found) >= _MAX_CANDIDATES
            or not response.ok
            or not eligible(response.url)
        ):
            return
        kind = _kind(
            response.url,
            response.headers.get("content-type", ""),
            response.request.resource_type,
        )
        if not kind:
            return
        if interactive:
            if len(observed) >= _MAX_CANDIDATES:
                observed.pop(next(iter(observed)))
            observed[response.frame, response.url] = kind
        if interactive and (
            response.request not in pending
            or selected is None
            or not _in_player(response.frame, selected)
        ):
            return
        _log.debug("Browser candidate kind=%s status=%d", kind, response.status)
        found[response.url] = kind
        ready.set()

    def clear_frame(frame: "Frame") -> None:
        nonlocal playing
        if frame == page.main_frame:
            found.clear()
            observed.clear()
            playing = None
            ready.clear()
        elif frame == selected:
            found.clear()
            playing = None
            ready.clear()
        for key in list(observed):
            if key[0] == frame:
                del observed[key]

    page.on("framenavigated", clear_frame)
    page.on("framedetached", clear_frame)
    page.on("popup", close_popup)
    page.on("response", response_seen)
    page.on("close", lambda _: ready.set())
    await page.goto(url, wait_until="commit")
    if tile is None:
        await ready.wait()
        await asyncio.sleep(0.8)
        if page.is_closed():
            raise DiscoveryError("Browser closed before media appeared")
        return found

    # A page may have already loaded all of its playlists. Make those
    # available immediately, without automatically taking a preview.
    next_frame = 0.0
    check_source_at = 0.0
    settle_at = 0.0
    previous: tuple[str, ...] = ()
    valid_labels: list[tuple[str, ...]] = []
    while not page.is_closed():
        now = time.monotonic()
        if playing is not None and playing in observed:
            return {playing[1]: observed[playing]}
        feeds = found.copy() or {
            src: kind
            for (frame, src), kind in observed.items()
            if kind in {"hls", "dash"}
            and (selected is None or _in_player(frame, selected))
        }
        sources = tuple(feeds)
        if sources != previous:
            check_source_at = now + 0.8
            # Qt can still show an earlier list while variants arrive. Its
            # indices remain valid only when the same URLs are still first.
            # At most one snapshot per list length, bounded by _MAX_CANDIDATES.
            if sources[: len(previous)] != previous:
                valid_labels.clear()
            previous = sources
            tile.labels = tuple(
                f"{i}. {kind.upper()} · {urlsplit(src).hostname}"
                for i, (src, kind) in enumerate(feeds.items(), 1)
            )
            if sources:
                valid_labels.append(tile.labels)
            _log.info("Tile browser sources=%d after_input=%s", len(feeds), bool(found))
        choice = tile.choice
        if choice is not None:
            labels, index = choice
            if any(labels is snapshot for snapshot in valid_labels):
                if index == 0:
                    return feeds
                if 0 < index <= len(labels):
                    src = previous[index - 1]
                    return {src: feeds[src]}
            tile.choice = None
        if found and not tile.selecting.is_set():
            if not settle_at:
                settle_at = now + 0.8
            if now >= settle_at and len(found) == 1:
                return found
        else:
            settle_at = 0
        if (
            sources
            and selected is None
            and not tile.selecting.is_set()
            and now >= check_source_at
        ):
            check_source_at = now + 1
            candidates = [src for src in sources if (page.main_frame, src) in observed]
            index = await page.evaluate(_MATCH_SOURCE, candidates)
            if (
                type(index) is int
                and 0 <= index < len(candidates)
                and tile.choice is None
                and tile.commands.empty()
                and not tile.selecting.is_set()
                and selected is None
                and (page.main_frame, candidates[index]) in observed
            ):
                src = candidates[index]
                _log.info("Tile browser matched page source kind=%s", feeds[src])
                return {src: feeds[src]}
        await tile.handle_input(page)
        if now >= next_frame:
            # A low-rate preview exists only during discovery. Native
            # playback never receives browser frames or browser audio.
            tile.frame = await page.screenshot(type="jpeg", quality=65, timeout=4000)
            next_frame = time.monotonic() + 0.25
        await asyncio.sleep(0.04)
    raise DiscoveryError("Browser closed before media appeared")


def _launch_failure(exc: Exception) -> str:
    # Only classify the message. Raw Playwright exceptions include paths,
    # proxy arguments, temporary profile names and browser output.
    detail = str(exc).lower()
    if (
        isinstance(exc, FileNotFoundError)
        or "doesn't exist" in detail
        or "not found" in detail
    ):
        return "missing"
    if isinstance(exc, PermissionError) or any(
        word in detail for word in ("access is denied", "eacces", "eperm")
    ):
        return "permission"
    if isinstance(exc, TimeoutError) or "timeout" in detail:
        return "timeout"
    if "closed" in detail or "exited" in detail:
        return "exited"
    return "startup"


def _portable_browser() -> str | None:
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return None
    exe = Path(sys.executable).parent / "_internal" / "browser" / "chrome.exe"
    return str(exe) if exe.is_file() else None


async def _launch(
    engine: "BrowserType", interactive: bool, *, bundled_only: bool = False
) -> "Browser":
    from playwright.async_api import Error

    opts = network_opts()
    configured = os.environ.get("GP_CHROMIUM_PATH")
    bundled = _portable_browser()
    targets: list[tuple[str, str | None, str | None]] = []
    if bundled_only:
        if not bundled:
            raise DiscoveryError("Portable browser missing from ZIP")
        targets.append(("bundled", bundled, None))
    elif configured:
        targets.append(("configured", configured, None))
    elif sys.platform == "win32":
        if bundled:
            targets.append(("bundled", bundled, None))
        else:
            _log.warning("Portable browser missing, checking installed browsers")
        targets.extend([("msedge", None, "msedge"), ("chrome", None, "chrome")])
    else:
        targets.append(("chromium", None, None))
    failures = []
    for target, path, channel in targets:
        try:
            browser = await engine.launch(
                headless=True,
                chromium_sandbox=True,
                executable_path=path,
                channel=channel,
                proxy={"server": opts.proxy} if opts.proxy else None,
                args=["--mute-audio"]
                + ([] if opts.proxy or opts.use_env else ["--no-proxy-server"]),
                timeout=15000,
            )
        except (Error, OSError, TimeoutError) as exc:
            reason = _launch_failure(exc)
            _log.warning("Browser launch failed target=%s reason=%s", target, reason)
            failures.append(reason)
            continue
        _log.info("Browser launched target=%s interactive=%s", target, interactive)
        return browser
    if bundled_only:
        raise DiscoveryError(f"Portable browser launch failed ({failures[0]})")
    if configured:
        raise DiscoveryError(
            translate("BrowserDiscovery", "Check the browser set in GP_CHROMIUM_PATH")
        )
    if "permission" in failures:
        raise DiscoveryError(
            translate("BrowserDiscovery", "Permission denied when starting the browser")
        )
    if "timeout" in failures:
        raise DiscoveryError(translate("BrowserDiscovery", "Browser startup timed out"))
    if sys.platform == "win32":
        if all(reason == "missing" for reason in failures):
            raise DiscoveryError(
                translate(
                    "BrowserDiscovery",
                    "No browser found. Extract the full portable ZIP or set GP_CHROMIUM_PATH.",
                )
            )
        raise DiscoveryError(
            translate("BrowserDiscovery", "Browser startup failed. Check the log.")
        )
    raise DiscoveryError(translate("BrowserDiscovery", "Could not start Chromium"))


@asynccontextmanager
async def _started_browser(
    interactive: bool, *, bundled_only: bool = False
) -> "AsyncGenerator[Browser, None]":
    try:
        from playwright.async_api import Error, async_playwright
    except ImportError:
        raise DiscoveryError(
            "Install the optional Playwright browser package"
        ) from None

    launched = False
    try:
        async with async_playwright() as driver:
            async with await _launch(
                driver.chromium, interactive, bundled_only=bundled_only
            ) as browser:
                launched = True
                yield browser
    except (Error, OSError) as exc:
        if launched:
            raise DiscoveryError("Browser navigation failed") from None
        _log.warning("Playwright driver failed reason=%s", _launch_failure(exc))
        raise DiscoveryError(
            translate(
                "BrowserDiscovery",
                "Playwright driver failed to start. Extract the complete ZIP.",
            )
        ) from None


async def check_browser_startup() -> None:
    """Exercise the in-tile launch path from the packaged app, offline."""
    async with _started_browser(
        interactive=True,
        bundled_only=sys.platform == "win32" and getattr(sys, "frozen", False),
    ) as browser:
        async with asyncio.timeout(10):
            page = await browser.new_page()
            if await page.evaluate("1 + 1") != 2:
                raise DiscoveryError("Browser page check failed")


async def _browse(url: str, tile: BrowserSession | None) -> _Discovery:
    interactive = tile is not None
    async with _started_browser(interactive) as browser:
        try:
            async with asyncio.timeout(_INTERACTIVE if interactive else _PATIENCE):
                return await _observe(browser, url, tile)
        except TimeoutError:
            if tile is not None and tile.labels:
                raise DiscoveryError(
                    "Timed out waiting for a stream selection"
                ) from None
            raise DiscoveryError("No playable media appeared before timeout") from None


async def _discover(
    url: str, tile: BrowserSession | None, stop: threading.Event
) -> _Discovery:
    task = asyncio.create_task(_browse(url, tile))
    try:
        while not task.done():
            if stop.is_set():
                raise ReadingStopped
            await asyncio.wait({task}, timeout=0.1)
        return task.result()
    finally:
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


def _handoff(url: str, kind: str, agent: str = "") -> ResolvedVideo:
    from gridplayer.utils.url_resolve.resolver_base import DirectResolver
    from gridplayer.utils.url_resolve.resolver_streamlink import StreamlinkResolver
    from gridplayer.utils.url_resolve.resolver_yt_dlp import YoutubeDLResolver

    if kind == "file":
        return DirectResolver(url).resolve()
    if kind == "dash":
        return YoutubeDLResolver(url).resolve()
    return StreamlinkResolver.from_browser_hls(url, agent)


def discover_video(
    url: str, stop: threading.Event, *, tile: BrowserSession | None = None
) -> ResolvedVideo:
    if not eligible(url):
        raise DiscoveryError("Unsupported browser link")
    started = time.monotonic()
    _log.info("Browser discovery requested interactive=%s", tile is not None)
    while not _slot.acquire(timeout=0.1):
        if stop.is_set():
            raise ReadingStopped
    try:
        if stop.is_set():
            raise ReadingStopped
        discovery = asyncio.run(_discover(url, tile, stop))
        found = discovery.feeds
    finally:
        if tile is not None:
            tile.finished.set()
        _slot.release()
    _log.info(
        "Browser closed candidates=%d elapsed_ms=%d",
        len(found),
        (time.monotonic() - started) * 1000,
    )
    candidates = sorted(found.items(), key=lambda item: item[1] == "file")
    for media, kind in candidates[:3]:
        if stop.is_set():
            raise ReadingStopped
        try:
            video = _handoff(media, kind, discovery.user_agent)
        except Exception as exc:
            _log.debug(
                "Browser candidate rejected kind=%s error=%s", kind, type(exc).__name__
            )
            continue
        if video.streams:
            _log.info("Browser media selected kind=%s", kind)
            return replace(video, title=urlsplit(url).hostname or "Browser")
    raise DiscoveryError("No compatible media found")
