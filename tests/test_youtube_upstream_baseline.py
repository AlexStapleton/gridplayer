"""Run with python -m pytest from each checkout. No live media required."""

from unittest.mock import patch

import pytest

from gridplayer.utils.url_resolve import resolver_yt_dlp as yt
from gridplayer.utils.url_resolve import url_resolve as routing

URL = "https://www.youtube.com/watch?v=KjxOiN9tQ-s"


def test_watch_routing():
    with patch.object(routing, "Settings") as settings:
        settings.return_value.get.return_value.get_resolver.return_value = None
        assert [cls for _, cls in routing._pick_resolvers(URL)] == [
            yt.YoutubeDLResolver
        ]


@pytest.mark.parametrize(
    ("height", "codec", "itag"),
    [(1080, "avc1", "137"), (1440, "av01", "400"), (2160, "av01", "401")],
)
def test_split_tracks(height, codec, itag):
    resolver = yt.YoutubeDLResolver(URL)
    video = {
        "format_id": itag,
        "protocol": "https",
        "url": "https://example.invalid/video",
        "ext": "mp4",
        "container": "mp4_dash",
        "video_ext": "mp4",
        "vcodec": codec,
        "acodec": "none",
        "height": height,
        "width": height * 16 // 9,
        "resolution": f"{height * 16 // 9}x{height}",
        "filesize": 10000000,
    }
    audio = {
        "format_id": "140",
        "protocol": "https",
        "url": "https://example.invalid/audio",
        "ext": "m4a",
        "container": "m4a_dash",
        "video_ext": "none",
        "vcodec": "none",
        "acodec": "mp4a.40.2",
        "resolution": "audio only",
        "filesize": 1000000,
    }
    resolver.__dict__["_video_info"] = {
        "extractor": "youtube",
        "extractor_key": "Youtube",
        "id": "KjxOiN9tQ-s",
        "title": "Synthetic",
        "duration": 120,
        "is_live": False,
        "formats": [audio, video],
    }
    with (
        patch.object(yt, "Settings") as settings,
        patch.object(yt, "is_fragmented_stream", return_value=False),
    ):
        settings.return_value.get.return_value = True
        _, selected = resolver.streams.best
    assert selected.url == video["url"]
    assert selected.audio_tracks.best[1].url == audio["url"]
    assert selected.protocol == "http_hls"
