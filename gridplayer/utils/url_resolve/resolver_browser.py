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


def _in_player(frame: "Frame", selected: "Frame") -> bool:
    current: Frame | None = frame
    while current is not None:
        if current == selected:
            return True
        current = current.parent_frame
    return False


async def _pick_feed(page: "Page", found: dict[str, str]) -> dict[str, str]:
    """Use an isolated tab so the event page cannot control the picker."""
    picker = await page.context.new_page()
    choices = list(found)
    labels = [
        f"{i}. {found[url].upper()} · {urlsplit(url).hostname}"
        for i, url in enumerate(choices, 1)
    ]
    await picker.set_content("""
        <title>GridPlayer</title>
        <style>
            body {background:#222;color:white;font:18px system-ui;
                  max-width:38em;margin:8vh auto;padding:1em}
            button {display:block;width:100%;text-align:left;padding:1em;
                    margin:.5em 0;font:inherit;border:0;border-radius:.4em;
                    overflow-wrap:anywhere;cursor:pointer}
            button:hover,button:focus {background:#ace}
        </style>
        <h2></h2><p></p>
    """)
    await picker.bring_to_front()
    index = await picker.evaluate(
        """([title, hint, labels]) => new Promise(resolve => {
        document.querySelector("h2").textContent = title;
        document.querySelector("p").textContent = hint;
        labels.forEach((label, i) => {
            const button = document.createElement("button");
            button.textContent = label;
            button.onclick = () => resolve(i);
            document.body.append(button);
        });
    })""",
        [
            translate("BrowserDiscovery", "Choose a stream for GridPlayer"),
            translate(
                "BrowserDiscovery",
                "Some streams may be different qualities of the same feed.",
            ),
            [
                translate("BrowserDiscovery", "Auto (try up to three streams)"),
                *labels,
                translate("BrowserDiscovery", "Cancel"),
            ],
        ],
    )
    if index == 0:
        return found
    if index > len(choices):
        raise DiscoveryError(
            translate("BrowserDiscovery", "Stream selection cancelled")
        )
    url = choices[index - 1]
    return {url: found[url]}


async def _observe(browser: "Browser", url: str, interactive: bool) -> _Discovery:
    context = await browser.new_context(
        accept_downloads=False,
        service_workers="block",
        user_agent=network_opts().user_agent or None,
    )
    try:
        page = await context.new_page()
        # Read from the blank tab before any third-party scripts can run.
        agent = await page.evaluate("navigator.userAgent")
        return _Discovery(await _watch_page(page, url, interactive), agent)
    finally:
        await context.close()


async def _watch_page(page: "Page", url: str, interactive: bool) -> dict[str, str]:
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
        for key in list(observed):
            if key[0] == frame:
                del observed[key]

    page.on("framenavigated", clear_frame)
    page.on("framedetached", clear_frame)
    page.on("popup", close_popup)
    page.on("response", response_seen)
    page.on("close", lambda _: ready.set())
    await page.goto(url, wait_until="commit")
    while True:
        await ready.wait()
        if page.is_closed():
            raise DiscoveryError("Browser closed before media appeared")
        # A second selection during the collection window resets the candidates.
        await asyncio.sleep(0.8)
        if playing is not None and playing in observed:
            return {playing[1]: observed[playing]}
        if found:
            if interactive and len(found) > 1:
                return await _pick_feed(page, found.copy())
            return found
        if playing is not None and playing[1].startswith("blob:"):
            # A MediaSource URL does not identify its backing manifest.
            feeds = {
                src: kind
                for (frame, src), kind in observed.items()
                if frame == playing[0] and kind in {"hls", "dash"}
            }
            if feeds:
                return await _pick_feed(page, feeds)
        ready.clear()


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
                headless=not interactive,
                chromium_sandbox=True,
                executable_path=path,
                channel=channel,
                proxy={"server": opts.proxy} if opts.proxy else None,
                args=None if opts.proxy or opts.use_env else ["--no-proxy-server"],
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
    """Exercise the visible launch path from the packaged app, offline."""
    async with _started_browser(
        interactive=True,
        bundled_only=sys.platform == "win32" and getattr(sys, "frozen", False),
    ) as browser:
        async with asyncio.timeout(10):
            page = await browser.new_page()
            if await page.evaluate("1 + 1") != 2:
                raise DiscoveryError("Browser page check failed")


async def _browse(url: str, interactive: bool) -> _Discovery:
    async with _started_browser(interactive) as browser:
        try:
            async with asyncio.timeout(_INTERACTIVE if interactive else _PATIENCE):
                return await _observe(browser, url, interactive)
        except TimeoutError:
            raise DiscoveryError("No playable media appeared before timeout") from None


async def _discover(url: str, interactive: bool, stop: threading.Event) -> _Discovery:
    task = asyncio.create_task(_browse(url, interactive))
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
    url: str, stop: threading.Event, *, interactive: bool
) -> ResolvedVideo:
    if not eligible(url):
        raise DiscoveryError("Unsupported browser link")
    started = time.monotonic()
    _log.info("Browser discovery requested interactive=%s", interactive)
    while not _slot.acquire(timeout=0.1):
        if stop.is_set():
            raise ReadingStopped
    try:
        if stop.is_set():
            raise ReadingStopped
        discovery = asyncio.run(_discover(url, interactive, stop))
        found = discovery.feeds
    finally:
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
