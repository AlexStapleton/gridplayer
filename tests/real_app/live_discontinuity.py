"""Compare native HLS, playlist proxy and Streamlink across a timestamp reset."""

from gridplayer.params.static import URLResolver
from tests.real_app.scenarios.live import _picture

SETTINGS = {"streaming/resolver_priority": "direct"}


def scenario(d):
    directory = d.media.hls / "v0"
    feeds = []
    for resolver, use_streamlink in (
        ("direct", False),
        ("streamlink", False),
        ("streamlink", True),
    ):
        d.change_setting("streaming/resolver_priority", URLResolver(resolver))
        d.change_setting("streaming/hls_via_streamlink", use_streamlink)
        source = d.serve_live(directory)
        d.open(source.url)
        tile = d.wait_for_cell(source.url)
        feeds.append((source, tile, tile.video_driver))
        d.check("live", tile.is_live, tile.stream.transport)
    d.check(
        "three transports",
        [t.stream.transport for _, t, _ in feeds] == ["direct", "hls_proxy", "hls"],
        [t.stream.transport for _, t, _ in feeds],
    )
    # The 30 s fixture wraps at #EXT-X-DISCONTINUITY. Allow the five
    # advertised segments to play through even with a full live buffer.
    d.wait(42)
    for source, tile, driver in feeds:
        frame = _picture(tile)
        d.wait_until(
            lambda t=tile, f=frame: bool(_picture(t)) and _picture(t) != f,
            "picture advances after discontinuity",
        )
        d.check(
            "same playback session",
            tile.is_video_initialized
            and tile.video_driver is driver
            and source.asked > 2,
            tile.stream.transport,
        )
        d.check(
            "audio track retained", tile.video_driver.media.cur_audio_track is not None
        )
