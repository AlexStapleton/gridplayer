"""Short-lived, opt-in discovery for trusted pages. Playback never uses Chromium."""

import asyncio
import hashlib
import logging
import os
import sys
import threading
from dataclasses import replace
from urllib.parse import urlsplit

from streamlink import PluginError

from gridplayer.models.browser_feed import MAX_MANIFEST_BYTES, feed_info
from gridplayer.params.static import BrowserMedia
from gridplayer.settings import Settings
from gridplayer.utils.list_progress import Throttled
from gridplayer.utils.network import network_opts
from gridplayer.utils.url_resolve.resolver_base import DirectResolver, URLResolverBase
from gridplayer.utils.url_resolve.resolver_streamlink import StreamlinkResolver
from gridplayer.utils.url_resolve.resolver_yt_dlp import YoutubeDLResolver
from gridplayer.utils.url_resolve.static import (
    BadURLException,
    FeedUnavailable,
    NoResolverPlugin,
    ResolvedVideo,
    StreamOfflineError,
)

# A grid can open many pages at once, each on its own resolver thread.
_slot = threading.BoundedSemaphore(1)
DISCOVERY_SECONDS = 12


def _web(url):
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return (
        parts.scheme in {"http", "https"}
        and bool(parts.hostname)
        and parts.username is None
    )


def _kind(response):
    if not response.ok or not _web(response.url) or response.request.method != "GET":
        return None
    path = urlsplit(response.url).path.lower()
    mime = response.headers.get("content-type", "").partition(";")[0].strip().lower()
    if mime.startswith(("text/html", "application/json")):
        return None
    if path.endswith(".m3u8") or mime in {
        "application/vnd.apple.mpegurl",
        "application/x-mpegurl",
        "audio/mpegurl",
    }:
        return "hls"
    if path.endswith(".mpd") or mime == "application/dash+xml":
        return "dash"
    if (
        response.request.resource_type == "media"
        and not path.endswith((".m4s", ".ts"))
        and mime in {"video/mp4", "video/webm"}
    ):
        return "file"
    return None


async def _read_manifest(response, kind, details):
    # Only use small responses already requested by the page. Metadata is
    # optional and should never prevent the actual resolver from running.
    from playwright.async_api import Error

    try:
        body = await asyncio.wait_for(response.body(), timeout=0.4)
    except (TimeoutError, Error):
        return
    details[response.url] = feed_info(response.url, kind, body)


async def _read_file_details(page, found, details):
    """Read metadata the page has already loaded without starting any media."""
    from playwright.async_api import Error

    try:
        rows = await asyncio.wait_for(
            page.evaluate("""() => Array.from(
          document.querySelectorAll('video,audio')).slice(0,16).map(m =>
          [m.currentSrc, m.videoHeight, m.duration, m.audioTracks?.length])"""),
            timeout=0.4,
        )
    except (TimeoutError, Error):
        return
    if not isinstance(rows, list):
        return
    for row in rows[:16]:
        if not isinstance(row, list) or len(row) != 4:
            continue
        url, height, duration, count = row
        if not isinstance(url, str) or url not in found or found[url][0] != "file":
            continue
        info = feed_info(url, "file")
        live = duration == float("inf")
        timed = type(duration) in (float, int) and 0 < duration < float("inf")
        details[url] = replace(
            info,
            heights=(height,) if type(height) is int and 0 < height <= 16384 else (),
            audio_count=count if type(count) is int and 0 < count <= 256 else None,
            live=live if timed or live else None,
            preview=not live and (info.preview or (timed and duration <= 30)),
        )


async def _observe(
    browser, url, opts, check, preferred=BrowserMedia.AUTO, details=None
):
    context = await browser.new_context(
        user_agent=opts.user_agent or None, accept_downloads=False
    )
    page = await context.new_page()
    found = {}
    manifests = {}

    def observe(response):
        kind = _kind(response)
        if kind and len(found) < 16:
            headers = response.request.headers
            # Never export browser credentials, cookies or arbitrary page headers.
            safe = {
                k: headers[k]
                for k in ("user-agent", "referer", "origin")
                if k in headers
            }
            found.setdefault(response.url, (kind, safe))
            if details is not None and kind != "file" and len(manifests) < 8:
                size = response.headers.get("content-length", "")
                if (
                    size.isascii()
                    and size.isdigit()
                    and len(size) < 9
                    and 0 < int(size) <= MAX_MANIFEST_BYTES
                    and response.headers.get("content-encoding", "identity")
                    == "identity"
                ):
                    manifests[response.url] = response

    page.on("response", observe)
    # A host can accept a connection and never send a response. A closed
    # tile shouldn't hold the only browser until the navigation times out.
    check()
    navigation = asyncio.create_task(page.goto(url, wait_until="commit"))
    try:
        while not navigation.done():
            await asyncio.wait({navigation}, timeout=0.1)
            check()
        await navigation
    finally:
        if not navigation.done():
            navigation.cancel()
            await asyncio.gather(navigation, return_exceptions=True)
    while not found:
        check()
        await asyncio.sleep(0.1)

    # Allow a second feed to appear even when the preferred type arrived
    # first. Keep the browser lifetime independent of the number of feeds.
    for _ in range(6):
        check()
        await asyncio.sleep(0.1)
    check()

    if details is not None:
        reads = [
            _read_manifest(response, found[key][0], details)
            for key, response in manifests.items()
        ]
        if any(kind == "file" for kind, _ in found.values()):
            reads.append(_read_file_details(page, found, details))
        await asyncio.gather(*reads)
        check()

    def priority(item):
        kind, _headers = item[1]
        info = (details or {}).get(item[0]) or feed_info(item[0], kind)
        return kind != preferred.value, *info.priority(), kind == "file"

    return sorted(found.items(), key=priority)


async def _discover(url, check, details=None):
    try:
        from playwright.async_api import Error, async_playwright
    except ImportError:
        raise NoResolverPlugin("Playwright unavailable") from None

    opts = network_opts()
    preferred = Settings().get("streaming/browser_media")
    launch = {}
    if (
        sys.platform == "win32"
        and getattr(sys, "frozen", False)
        and not os.getenv("GP_CHROMIUM_PATH")
    ):
        launch["channel"] = "msedge"
    if opts.proxy:
        launch["proxy"] = {"server": opts.proxy}
    elif not opts.use_env:
        launch["args"] = ["--no-proxy-server"]
    try:
        async with async_playwright() as driver:
            async with await driver.chromium.launch(
                chromium_sandbox=True,
                executable_path=os.getenv("GP_CHROMIUM_PATH"),
                timeout=DISCOVERY_SECONDS * 1000,
                **launch,
            ) as browser:
                async with asyncio.timeout(DISCOVERY_SECONDS):
                    return await _observe(browser, url, opts, check, preferred, details)
    except (Error, TimeoutError, OSError) as exc:
        # Browser exceptions can contain signed links and the page's request log.
        logging.getLogger(__name__).debug("Discovery failed (%s)", type(exc).__name__)
        check()
        raise NoResolverPlugin(
            "Discovery timed out" if isinstance(exc, TimeoutError) else "Browser failed"
        ) from None


def _feed_id(url, kind):
    # The query often contains a rotating signature. Never persist the
    # media URL or use it as a menu label.
    parts = urlsplit(url)
    identity = (kind, parts.scheme, parts.netloc.lower(), parts.path)
    return hashlib.sha256(repr(identity).encode()).hexdigest()


class _BrowserFile(DirectResolver):
    # The original page must remain available for renewal and the player
    # cannot reproduce the browser request headers on its own.
    force_relay = True


class BrowserResolver(URLResolverBase):
    is_able_to_handle = staticmethod(_web)

    def _check(self):
        if isinstance(self.progress, Throttled):
            self.progress.check_stopped()

    def resolve(self, feed: str = "") -> ResolvedVideo:
        self._check()
        while not _slot.acquire(timeout=0.1):
            self._check()
        try:
            self._check()
            details = {}
            candidates = asyncio.run(_discover(self.url, self._check, details))
        finally:
            _slot.release()

        # Do not reapply page patterns to a CDN URL, even on the same host.
        # Keep the original page as the tile's URL for proxy renewal.
        self._log.debug("Playwright found %d media candidates", len(candidates))
        choices = {}
        for url, (kind, headers) in candidates:
            key = _feed_id(url, kind)
            choices.setdefault(key, (url, kind, headers))
        feeds = tuple(
            (key, "MP4/WebM" if kind == "file" else kind.upper())
            for key, (_, kind, _) in sorted(choices.items())
        )
        info = {
            key: details.get(url) or feed_info(url, kind)
            for key, (url, kind, _) in choices.items()
        }
        # An explicit selection must never fall through to a different
        # feed or the generic page resolver.
        keys = [feed] if feed else list(choices)[:3]
        for index, key in enumerate(keys):
            if key not in choices:
                raise FeedUnavailable
            url, kind, headers = choices[key]
            self._check()
            if kind == "file":
                resolvers = (("Direct", _BrowserFile),)
            elif kind == "dash":
                resolvers = (("yt-dlp", YoutubeDLResolver),)
            else:
                resolvers = (
                    ("Streamlink", StreamlinkResolver),
                    ("yt-dlp", YoutubeDLResolver),
                )
            for name, resolver in resolvers:
                try:
                    # Streamlink already raises NoResolverPlugin on a miss.
                    # Avoid a second session and a duplicate redirect probe.
                    if resolver is StreamlinkResolver or resolver.is_able_to_handle(
                        url
                    ):
                        video = resolver(
                            url, headers=headers, progress=self.progress
                        ).resolve()
                        media = "MP4/WebM" if kind == "file" else kind.upper()
                        self._log.info("Playwright selected %s via %s", media, name)
                        return replace(
                            video,
                            title=self.url,
                            browser_source=media,
                            browser_feeds=feeds,
                            browser_feed=key,
                            browser_details=info,
                            browser_alternates=tuple(keys[index + 1 :]),
                        )
                except (
                    BadURLException,
                    NoResolverPlugin,
                    PluginError,
                    StreamOfflineError,
                ):
                    continue
        raise NoResolverPlugin("No compatible feed" if choices else "No media found")
