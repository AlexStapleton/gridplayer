"""Run all four grid sizes in the performance dashboard with generated media."""

import json
from unittest.mock import patch

SETTINGS = {"playlist/warn_many_cells": False}


def scenario(d):
    from gridplayer.dialogs import performance

    def inspect(dialog):
        d.check("benchmark enabled", dialog.run.isEnabled())
        # Exercise the optional Windows row even on an offscreen Linux run.
        counters = {
            **dialog.monitor.sample(),
            "private_mib": 125.5,
            "gpu_dedicated_mib": 85,
            "gpu_shared_mib": 30,
            "handles": 123,
        }
        with patch.object(dialog.monitor, "sample", return_value=counters):
            dialog.refresh()
            d.check("private memory shown", "125.5 MiB" in dialog.info.text())
            d.check("GPU memory shown", "85 MiB" in dialog.info.text())
            d.check("process handles shown", "Handles 123" in dialog.info.text())
        clip = d.media.clips[0]
        with patch.object(
            performance.QFileDialog, "getOpenFileName", return_value=(str(clip), "")
        ):
            dialog.run.click()
        d.wait_until(lambda: not dialog.ids, "benchmark ended", timeout=100)
        result = dialog.report
        d.check(
            "all stages",
            result.get("benchmark") == "complete"
            and [s["tiles"] for s in result["stages"]] == [1, 4, 9, 16],
        )
        for stage in result["stages"]:
            tiles = stage["samples"][-1]["tiles"]
            d.check(
                f"playing {len(tiles)}",
                len(tiles) == stage["tiles"] and all(t["playing"] for t in tiles),
            )
        path = d.out / "performance.json"
        with patch.object(
            performance.QFileDialog, "getSaveFileName", return_value=(str(path), "")
        ):
            dialog.export()
        d.check("no paths", clip.name not in path.read_text())
        d.check("export", json.loads(path.read_text()) == result)
        d.check(
            "summaries", all("cpu_percent" in s["summary"] for s in result["stages"])
        )
        d.shot("results", dialog)
        d.check("removed temporary tiles", not d.cells)
        dialog.start(clip)
        dialog.run.click()
        d.check("cancelled", not d.cells and result["benchmark"] == "cancelled")

    with patch.object(performance, "SECONDS", 2):
        d.through_modal(lambda: d.act(None, "Performance"), "dashboard", inspect)
