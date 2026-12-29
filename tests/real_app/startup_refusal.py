"""MPV with a healthy neighbor and split tracks refused during startup."""

import json
from collections import Counter
from dataclasses import replace
from unittest.mock import patch

from gridplayer.dialogs.playback_stats import PlaybackDialog
from gridplayer.models.stream import HashableDict, Stream, Streams, StreamSessionOpts
from gridplayer.params.static import URLResolver
from gridplayer.utils.url_resolve.static import ResolvedVideo
from tests.real_app.driver import RangesHandler

SETTINGS = {"player/video_driver": "mpv_sw", "video_defaults/network_retry_mode": "off"}


def scenario(d):
    lookups = Counter()
    denied = Counter()

    class Files(RangesHandler):
        def do_GET(self):
            path, _, key = self.path.partition("?")
            if path == "/audio.mp4" and key == "lowaudio2":
                return self.send_error(404)
            if (path == "/audio.mp4" and key in {"sound1", "silent1", "silent2"}) or (
                path == "/video.mp4"
                and key
                in {
                    "high1",
                    "high2",
                    "both1",
                    "both2",
                    "low-both",
                    "lowaudio1",
                    "lowaudio2",
                    "bad-low",
                }
            ):
                denied[key] += 1
                return self.send_error(403)
            return super().do_GET()

    base = d.serve(d.media.fragmented, Files)

    class LocalResolver:
        def __init__(self, url, **kwargs):
            self.name = url.rsplit("/", 1)[1]

        def resolve(self):
            lookups[self.name] += 1
            key = f"{self.name}{lookups[self.name]}"
            audio = Stream(
                url=f"{base}/audio.mp4?{key}",
                protocol="http_hls",
                session=StreamSessionOpts("test", HashableDict()),
                duration=300,
                piece_size=262144,
                is_audio_only=True,
            )
            video = replace(
                audio,
                url=f"{base}/video.mp4?{key}",
                is_audio_only=False,
                audio_tracks=Streams({"Sound": audio}),
            )
            low = replace(video, url=f"{base}/video.mp4?low-{self.name}")
            formats = {"1080p": low, "1440p": video}
            if self.name == "high":
                # Resolvers list less preferred formats first.
                bad = replace(low, url=f"{base}/video.mp4?bad-low")
                formats = {"1080p [other]": bad, **formats}
            return ResolvedVideo(
                title=self.name,
                youtube_id="local-video",
                is_live=False,
                streams=Streams(formats),
            )

    with patch(
        "gridplayer.utils.url_resolve.url_resolve._pick_resolvers",
        return_value=[(URLResolver.YT_DLP, LocalResolver)],
    ):
        d.open(base + "/neighbor")
        neighbor = d.wait_for_cell("/neighbor")
        for name, expected in (
            ("sound", "1440p"),
            ("high", "1080p"),
            ("both", None),
            ("silent", None),
            ("lowaudio", None),
        ):
            before = neighbor.time
            d.open(base + "/" + name)
            d.wait_until(
                lambda n=name: d.cell("/" + n).is_error or d.cell("/" + n).is_playable,
                name,
            )
            tile = d.cell("/" + name)
            if expected:
                d.wait_until(
                    lambda tile=tile: tile.time > 500 or tile.is_error,
                    "playback advances",
                )
                d.check(
                    "quality after refusal",
                    tile.is_playable and tile.stream.quality_playing == expected,
                    tile.stream.quality_playing,
                )
                d.check(
                    "sound present",
                    tile.is_playable
                    and tile.video_driver.media.cur_audio_track is not None,
                )
            elif name == "lowaudio":
                d.wait_until(lambda tile=tile: tile.is_error, "fallback audio failed")
            elif name == "silent":
                d.wait_until(lambda tile=tile: tile.is_error, "sound error")
                d.check(
                    "persistent audio refusal",
                    tile.stream.refused_track == "audio"
                    and tile.stream.quality_playing == "1440p"
                    and "403" in str(tile.status.last_error.code),
                )
            else:
                d.check(
                    "persistent refusal",
                    tile.is_error
                    and "403" in str(tile.status.last_error.code)
                    and denied["low-both"] > 0,
                )
            dialog = PlaybackDialog(tile)
            report = json.loads(dialog.report)
            dialog.close()
            if name == "high":
                d.check("skipped lower-ranked file", denied["bad-low"] == 0)
            if name == "lowaudio":
                d.check(
                    "final audio error survives cleanup",
                    report.get("failed_track") == "audio"
                    and report.get("failed_status") == 404,
                    report,
                )
            if name != "sound":
                d.check(
                    "report identifies refusal",
                    report.get("refused_status") == 403
                    and report.get("refused_track")
                    == ("audio" if name == "silent" else "video")
                    and report.get("refused_height") == 1440,
                )
            d.check(
                "selected quality in report",
                report.get("selected_height")
                == (1080 if name in {"high", "both", "lowaudio"} else 1440),
            )
            d.check(
                "one renewal",
                lookups[name] == 2 and denied[name + "1"] > 0,
                dict(lookups),
            )
            d.wait_until(
                lambda before=before: neighbor.time > before + 500, "neighbor continues"
            )
            d.check("neighbor never reloaded", lookups["neighbor"] == 1)
