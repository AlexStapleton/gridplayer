"""Play real HLS with a reproducible burst of simulated decoder drops."""

from unittest.mock import patch

from gridplayer.models.playback_stats import PlaybackStats
from tests.real_app.browser_discovery import SETTINGS as SETTINGS
from tests.real_app.browser_discovery import Page


def scenario(d):
    base = d.serve(d.media.root, Page)
    d.open(f"{base}/watch")
    tile = d.wait_for_cell("watch")
    stream = tile.stream
    timer = stream._pressure_timer
    d.check(
        "fixed ceiling without polling",
        not timer.isActive() and stream.quality_playing == "180p",
    )
    d.change_setting("streaming/auto_pressure", True)
    d.wait_until(
        lambda: timer.isActive() and not stream._adapt_timer.isActive(),
        "Auto watches pressure",
    )

    # Supply the same readings that the two-second timer would see. Only
    # the counters and clock are simulated. Reloads use the real player.
    def sample(drops):
        timer.stop()
        driver = tile.video_driver.video_driver
        with patch.object(
            driver,
            "playback_stats",
            side_effect=[PlaybackStats(dropped=n) for n in drops],
        ):
            for _ in drops:
                stream._sample_pressure()

    sample(range(0, 16, 4))
    d.wait_until(
        lambda: tile.is_playable and stream.quality_playing == "90p",
        "step down under repeated drops",
    )
    sample([0] * 15)
    d.wait_until(
        lambda: tile.is_playable and stream.quality_playing == "180p",
        "recover to fixed ceiling",
    )
    d.choose(tile, "menu_generator_stream_quality", "360p")
    d.wait_until(
        lambda: tile.is_playable and stream.quality_playing == "360p", "manual override"
    )
    d.check("manual choice stops polling", not timer.isActive())
