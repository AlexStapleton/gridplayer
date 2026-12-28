"""Repeated discovery and teardown. Run with --extra browser --with psutil."""

import gc
import json
import os
import sys
import time
from pathlib import Path
from weakref import WeakSet

import psutil
from PyQt6 import sip

from tests.real_app.bench.common import usage
from tests.real_app.browser_discovery import SETTINGS as BROWSER_SETTINGS
from tests.real_app.browser_discovery import Page

SOURCE = os.environ.get("GP_CHURN_SOURCE", "browser")
DIRECT = SOURCE == "direct"
SETTINGS = BROWSER_SETTINGS.copy()
if DIRECT:
    SETTINGS.pop("streaming/resolver_patterns")
    SETTINGS["streaming/resolver_priority"] = "direct"


def _usage():
    """Distinguish growth from library pages becoming private on Linux."""
    data = usage()
    if sys.platform == "linux":
        try:
            lines = Path("/proc/self/smaps_rollup").read_text().splitlines()
        except OSError:
            return data
        for line in lines:
            key, _, value = line.partition(":")
            if key in {"Rss", "Anonymous", "Private_Clean", "Private_Dirty"}:
                data[f"player_{key.lower()}_mib"] = round(
                    int(value.split()[0]) / 1024, 1
                )
    return data


def _lookup_objects():
    # Count without retaining the objects or importing new plugins in the test.
    from streamlink import Streamlink
    from streamlink.cache import Cache

    counts = {Streamlink: 0, Cache: 0}
    for obj in gc.get_objects():
        kind = type(obj)
        if kind is Streamlink or kind is Cache:
            counts[kind] += 1
    return {kind.__name__: count for kind, count in counts.items()}


def _browser_children():
    for child in psutil.Process().children(recursive=True):
        try:
            if (
                child.status() != psutil.STATUS_ZOMBIE
                and child.name()
                .lower()
                .startswith(("node", "chrome", "chromium", "headless_shell", "msedge"))
            ):
                yield child.pid
        except psutil.NoSuchProcess:
            pass


def _neighbor_only(d, neighbor):
    """Time-matched baseline without a second tile or a browser process."""
    duration = int(os.environ["GP_CHURN_SECONDS"])
    samples = []
    start = time.monotonic()
    previous = neighbor.time
    for second in range(1, duration + 1):
        d.pump(max(0, start + second - time.monotonic()))
        samples.append({**_usage(), "second": second, "position": neighbor.time})
        if second % 10 == 0 or second == duration:
            d.check(
                "local clip advancing",
                neighbor.is_video_initialized and neighbor.time != previous,
            )
            previous = neighbor.time
            (Path(d.out) / "usage.json").write_text(json.dumps(samples, indent=2))


def scenario(d):
    # Keep the window alive between cycles without adding another browser.
    d.open(d.media.feature)
    neighbor = d.wait_for_cell("feature.mkv")
    if SOURCE == "neighbor":
        return _neighbor_only(d, neighbor)
    hits = []

    class Counted(Page):
        def do_GET(self):
            if self.path == "/watch":
                hits.append(self.path)
            return super().do_GET()

    base = d.serve(d.media.root, Counted)
    samples = []
    closed_tiles = WeakSet()
    final_idle = float(os.getenv("GP_CHURN_FINAL_IDLE", "0"))
    cycles = int(os.environ.get("GP_CHURN_CYCLES", "5"))
    path = {"browser": "watch", "direct": "hls/master.m3u8"}[SOURCE]
    for cycle in range(1, cycles + 1):
        lookups = len(hits)
        before = neighbor.time
        d.open(f"{base}/{path}")
        tile = d.wait_for_cell(path)
        if not d.check("opened", tile.is_playable):
            return
        previous = tile.video_driver
        d.act(tile, "Reload")
        d.wait_until(
            lambda t=tile, old=previous: t.is_playable and t.video_driver is not old,
            "reloaded",
            timeout=40,
        )
        # Drivers return the previous sample and request a new one asynchronously.
        tile.video_driver.video_driver.playback_stats()
        d.pump(0.1)
        stats = tile.video_driver.video_driver.playback_stats()
        closed_tiles.add(tile)
        d.act(tile, "Close")
        d.wait_until(lambda: len(d.cells) == 1, "tile closed")
        d.wait_until(lambda: not list(_browser_children()), "browser and driver exited")
        d.check(
            "expected browser visits",
            len(hits) - lookups == (0 if DIRECT else 2),
            len(hits) - lookups,
        )
        d.check(
            "neighbor still playing",
            neighbor.is_video_initialized and neighbor.time != before,
        )
        d.wait_until(lambda t=tile: sip.isdeleted(t), "closed widget deleted")
        del tile, previous
        sample = {
            **_usage(),
            "cycle": cycle,
            "decoder": stats.decoder,
            "dropped": stats.dropped,
            "cache_seconds": stats.cache_seconds,
        }
        if cycle % 10 == 0 or cycle == cycles:
            started = time.monotonic()
            d.pump(1)
            sample["idle"] = _usage()
            if cycle == cycles and final_idle > 1:
                trace = sample["idle_trace"] = []
                while time.monotonic() - started < final_idle:
                    remaining = started + final_idle - time.monotonic()
                    d.pump(max(0, min(1, remaining)))
                    trace.append(
                        {"seconds": round(time.monotonic() - started, 2), **_usage()}
                    )
                sample["extended_idle"] = trace[-1] if trace else sample["idle"]
            gc.collect()
            d.pump(0.3)
            sample["settled"] = _usage()
            sample["retained_tiles"] = len(closed_tiles)
            sample["lookup_objects"] = _lookup_objects()
            d.check("no retained tile wrappers", not closed_tiles)
            proxy = d.player._managers_inst["stream_proxy"]._stream_proxy
            if proxy:
                sample["proxy"] = {
                    name: len(getattr(proxy.server, "_" + name))
                    for name in (
                        "sessions",
                        "streams",
                        "samples",
                        "failures",
                        "bases",
                        "renewals",
                        "playbacks",
                    )
                }
                d.check(
                    "proxy released closed tiles",
                    not any(sample["proxy"].values()),
                    sample["proxy"],
                )
        samples.append(sample)
        (Path(d.out) / "usage.json").write_text(json.dumps(samples, indent=2))
