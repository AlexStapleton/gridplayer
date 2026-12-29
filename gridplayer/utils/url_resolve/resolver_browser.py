"""Foreground-only discovery. Chromium never supplies frames to the player."""

import asyncio
import logging
import os
import sys
import threading
import time
from dataclasses import replace
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from gridplayer.utils.media_lists.list_progress import ReadingStopped
from gridplayer.utils.net.network import network_opts
from gridplayer.utils.url_resolve.static import ResolvedVideo

if TYPE_CHECKING:
    from playwright.async_api import Browser, Page, Response

_log = logging.getLogger(__name__)
_slot = threading.BoundedSemaphore(1)
_MAX_CANDIDATES = 12
_PATIENCE = 12
_INTERACTIVE = 60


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


async def _observe(browser: "Browser", url: str) -> dict[str, str]:
    context = await browser.new_context(accept_downloads=False, service_workers="block")
    found: dict[str, str] = {}
    try:
        page = await context.new_page()

        async def close_popup(popup: "Page") -> None:
            await popup.close()

        page.on("popup", close_popup)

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
            if kind:
                _log.debug("Browser candidate kind=%s status=%d", kind, response.status)
                found[response.url] = kind

        page.on("response", response_seen)
        await page.goto(url, wait_until="commit")
        while not found:
            if page.is_closed():
                raise DiscoveryError("Browser closed before media appeared")
            await asyncio.sleep(0.1)
        # Give the player a moment to request a master or a variant after a preview.
        await asyncio.sleep(0.8)
        return found
    finally:
        await context.close()


async def _browse(url: str, interactive: bool) -> dict[str, str]:
    try:
        from playwright.async_api import Error, async_playwright
    except ImportError:
        raise DiscoveryError(
            "Install the optional Playwright browser package"
        ) from None

    opts = network_opts()
    path = os.environ.get("GP_CHROMIUM_PATH")
    edge = sys.platform == "win32" and not path
    launched = False
    try:
        async with async_playwright() as driver:
            async with await driver.chromium.launch(
                headless=not interactive,
                chromium_sandbox=True,
                executable_path=path,
                channel="msedge" if edge else None,
                proxy={"server": opts.proxy} if opts.proxy else None,
                args=None if opts.proxy or opts.use_env else ["--no-proxy-server"],
                timeout=10000,
            ) as browser:
                launched = True
                async with asyncio.timeout(_INTERACTIVE if interactive else _PATIENCE):
                    return await _observe(browser, url)
    except TimeoutError:
        raise DiscoveryError("No playable media appeared before timeout") from None
    except (Error, OSError):
        message = (
            "Browser navigation failed"
            if launched
            else "Could not launch Edge or Chromium"
        )
        raise DiscoveryError(message) from None


async def _discover(
    url: str, interactive: bool, stop: threading.Event
) -> dict[str, str]:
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


def _handoff(url: str, kind: str) -> ResolvedVideo:
    from gridplayer.utils.url_resolve.resolver_base import DirectResolver
    from gridplayer.utils.url_resolve.resolver_streamlink import StreamlinkResolver
    from gridplayer.utils.url_resolve.resolver_yt_dlp import YoutubeDLResolver

    if kind == "file":
        return DirectResolver(url).resolve()
    if kind == "dash":
        return YoutubeDLResolver(url).resolve()
    return StreamlinkResolver(
        url if urlsplit(url).path.lower().endswith(".m3u8") else "hls://" + url
    ).resolve()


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
        found = asyncio.run(_discover(url, interactive, stop))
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
            video = _handoff(media, kind)
        except Exception as exc:
            _log.debug(
                "Browser candidate rejected kind=%s error=%s", kind, type(exc).__name__
            )
            continue
        if video.streams:
            _log.info("Browser media selected kind=%s", kind)
            return replace(video, title=urlsplit(url).hostname or "Browser")
    raise DiscoveryError("No compatible media found")
