"""Freeze a live manifest until the affected player releases it for retry."""

from tests.real_app.scenarios.live import _picture

SETTINGS = {
    "streaming/resolver_priority": "streamlink",
    "streaming/hls_via_streamlink": False,
    "video_defaults/network_retry_mode": "times",
    "video_defaults/network_retry_times": 1,
    "network/buffering_timeout": 5,
}


def scenario(d):
    live = d.serve_live(d.media.hls / "v0")
    d.open(live.url, d.media.feature)
    tile = d.wait_for_cell(live.url)
    neighbor = d.wait_for_cell("feature.mkv")
    other_driver = neighbor.video_driver
    driver = tile.video_driver
    before = neighbor.time
    playlist = live.playlist
    frozen = playlist()
    live.playlist = lambda: frozen
    try:
        if not d.wait_until(
            lambda: tile.video_driver is not driver,
            "stalled session released",
            timeout=50,
        ):
            return
    finally:
        live.playlist = playlist
    if not d.wait_until(
        lambda: tile.is_video_initialized and bool(_picture(tile)),
        "live video reloaded",
        timeout=25,
    ):
        return
    frame = _picture(tile)
    d.wait_until(
        lambda: bool(_picture(tile)) and _picture(tile) != frame, "new video moves"
    )
    d.check(
        "neighbor uninterrupted",
        neighbor.video_driver is other_driver and neighbor.time != before,
    )
    d.check("bounded retry", tile.recovery.retries == 1, tile.recovery.retries)
