"""Measure discovery separately from steady playback of a local HLS grid."""

import json
import os
from pathlib import Path
from time import monotonic

import psutil

from tests.real_app.bench.common import nested, usage
from tests.real_app.browser_churn import _browser_children
from tests.real_app.browser_discovery import SETTINGS as BROWSER_SETTINGS
from tests.real_app.driver import QuietHandler

SETTINGS = {
    **BROWSER_SETTINGS,
    "playlist/warn_many_cells": False,
    "streaming/auto_max_height": int(os.getenv("GP_GRID_CAP", "0")),
    "streaming/auto_pressure": os.getenv("GP_GRID_PRESSURE") == "1",
}


class GridPage(QuietHandler):
    def do_GET(self):
        if not self.path.startswith("/watch-"):
            return super().do_GET()
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(b"<script>fetch('/master.m3u8')</script>")


def _sample(tile):
    if not tile.is_playable:
        return {"playing": False}
    stats = tile.video_driver.video_driver.playback_stats()
    return {
        "playing": True,
        "height": tile.stream.pane_height_px,
        "quality": tile.stream.quality_playing,
        "waiting": tile.buffering.is_waiting,
        "decoder": stats.decoder,
        "drops": stats.dropped,
        "cache": stats.cache_seconds,
        "retries": tile.recovery.retries,
    }


def scenario(d):
    count = int(os.getenv("GP_GRID_CELLS", "4"))
    height = int(os.getenv("GP_GRID_HEIGHT", "720"))
    d.player.resize(round(height * 16 / 9), height)
    directory = Path(os.getenv("GP_GRID_MEDIA", d.media.hls))
    if not (directory / "master.m3u8").is_file():
        raise FileNotFoundError(directory / "master.m3u8")
    base = d.serve(directory, GridPage)
    start = monotonic()
    d.open(*(f"{base}/watch-{i}" for i in range(count)))
    if not d.wait_until(
        lambda: len(d.cells) == count and all(tile.is_playable for tile in d.cells),
        "grid playing",
        timeout=30 + count * 15,
    ):
        return
    result = {
        "load_seconds": round(monotonic() - start, 2),
        "driver": os.getenv("REAL_APP_VIDEO_DRIVER"),
        "window_height": d.player.height(),
        "scale": d.player.devicePixelRatioF(),
        "cap": SETTINGS["streaming/auto_max_height"],
        "pressure": SETTINGS["streaming/auto_pressure"],
        "samples": [],
    }
    d.wait_until(lambda: not list(_browser_children()), "discovery exited")
    nested(3)
    me = psutil.Process()
    processes = [me, *me.children(recursive=True)]
    for process in processes:
        process.cpu_percent()
    for tile in d.cells:
        _sample(tile)
    for _ in range(int(os.getenv("GP_GRID_SECONDS", "30"))):
        nested(1)
        cpu = sum(p.cpu_percent() for p in processes if p.is_running())
        result["samples"].append(
            {
                "elapsed": round(monotonic() - start, 2),
                "cpu_percent_one_core": round(cpu, 1),
                "tiles": [_sample(tile) for tile in d.cells],
            }
        )
    result["usage"] = usage()
    (Path(d.out) / "grid.json").write_text(json.dumps(result, indent=2))
    d.check(
        "all tiles using HLS",
        len(d.cells) == count
        and all(
            tile.is_playable and tile.stream.browser_source == "HLS" for tile in d.cells
        ),
    )
