"""Repeated discovery and teardown. Run with --extra browser --with psutil."""

import json
import os
from pathlib import Path

import psutil

from tests.real_app.bench.common import usage
from tests.real_app.browser_discovery import SETTINGS as SETTINGS
from tests.real_app.browser_discovery import Page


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


def scenario(d):
    # Keep the window alive between cycles without adding another browser.
    d.open(d.media.feature)
    neighbor = d.wait_for_cell("feature.mkv")
    hits = []

    class Counted(Page):
        def do_GET(self):
            if self.path == "/watch":
                hits.append(self.path)
            return super().do_GET()

    base = d.serve(d.media.root, Counted)
    samples = []
    for _ in range(int(os.environ.get("GP_CHURN_CYCLES", "5"))):
        lookups = len(hits)
        before = neighbor.time
        d.open(f"{base}/watch")
        tile = d.wait_for_cell("watch")
        previous = tile.video_driver
        d.act(tile, "Reload")
        d.wait_until(
            lambda t=tile, old=previous: t.is_playable and t.video_driver is not old,
            "reloaded",
            timeout=40,
        )
        d.act(tile, "Close")
        d.wait_until(lambda: len(d.cells) == 1, "tile closed")
        d.wait_until(lambda: not list(_browser_children()), "browser and driver exited")
        d.check(
            "one lookup per open and reload",
            len(hits) - lookups == 2,
            len(hits) - lookups,
        )
        d.check(
            "neighbor still playing",
            neighbor.is_video_initialized and neighbor.time != before,
        )
        samples.append(usage())
        (Path(d.out) / "usage.json").write_text(json.dumps(samples, indent=2))
