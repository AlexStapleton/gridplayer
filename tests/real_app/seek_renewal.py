"""Two MPV tiles with separate audio and video, as served by yt-dlp."""

from collections import Counter
from time import sleep
from unittest.mock import patch

from gridplayer.models.stream import HashableDict, Stream, Streams, StreamSessionOpts
from gridplayer.params.static import URLResolver
from gridplayer.utils.url_resolve.static import ResolvedVideo
from tests.real_app.driver import RangesHandler

SETTINGS = {"player/video_driver": "mpv_sw"}


def scenario(d):
    generations = Counter()
    refused = []
    seeking = False

    class Files(RangesHandler):
        def do_GET(self):
            file, _, key = self.path.partition("?")
            start = int(self.headers.get("Range", "bytes=0-")[6:].split("-")[0])
            if key == "left1" and file == "/video.mp4":
                sleep(0.04)
                if seeking and start > 10_500_000:
                    refused.append(start)
                    return self.send_error(403)
            return super().do_GET()

    base = d.serve(d.media.fragmented, Files)

    class LocalResolver:
        def __init__(self, url, **kwargs):
            self.name = url.rsplit("/", 1)[1]

        def resolve(self):
            generations[self.name] += 1
            key = f"{self.name}{generations[self.name]}"
            opts = StreamSessionOpts("test", HashableDict())
            audio = Stream(
                url=f"{base}/audio.mp4?{key}",
                protocol="http_hls",
                session=opts,
                duration=300,
                piece_size=262144,
                is_audio_only=True,
            )
            video = Stream(
                url=f"{base}/video.mp4?{key}",
                protocol="http_hls",
                session=opts,
                duration=300,
                piece_size=262144,
                audio_tracks=Streams({"Sound": audio}),
            )
            return ResolvedVideo(
                title=self.name, is_live=False, streams=Streams({"720p": video})
            )

    with patch(
        "gridplayer.utils.url_resolve.url_resolve._pick_resolvers",
        return_value=[(URLResolver.YT_DLP, LocalResolver)],
    ):
        d.open(base + "/left", base + "/right")
        left = d.wait_for_cell("/left")
        right = d.wait_for_cell("/right")
        before = right.time
        seeking = True
        for target in (200000, 250000, 40000):
            left.seek(target)
            d.wait_until(
                lambda t=target: t + 500 < left.time < t + 10000,
                f"playing beyond {target}",
            )
        d.check(
            "one expired video renewed",
            bool(refused) and generations == {"left": 2, "right": 1},
            dict(generations),
        )
        d.check(
            "other video advanced", right.is_playable and right.time > before + 1000
        )
        d.check(
            "audio remains present", left.video_driver.media.cur_audio_track is not None
        )
