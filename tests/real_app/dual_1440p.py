"""Exercise split 1440p tracks through the real yt-dlp adapter, proxy and MPV."""

import json
import os
from collections import Counter
from threading import Event
from unittest.mock import patch

from gridplayer.dialogs.playback_stats import PlaybackDialog
from gridplayer.params.static import URLResolver
from gridplayer.utils.url_resolve.resolver_yt_dlp import YoutubeDLResolver
from tests.real_app.driver import RangesHandler
from tests.real_app.media import _ffmpeg, _tone

SETTINGS = {"player/video_driver": "mpv_sw"}
if os.getenv("GP_TEST_1440P") not in {"retries", "rotate"}:
    SETTINGS["video_defaults/network_retry_mode"] = "off"


def scenario(d):
    case = os.getenv("GP_TEST_1440P", "renew")
    if case not in {
        "clean",
        "sound",
        "rotate",
        "renew",
        "alternate",
        "av1",
        "downgrade",
        "retries",
        "cancel",
    }:
        raise ValueError(case)
    folder = d.out / "media"
    folder.mkdir(exist_ok=True)
    _ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "testsrc2=size=2560x1440:rate=24:duration=20",
        "-c:v",
        "libvpx-vp9",
        "-deadline",
        "realtime",
        "-cpu-used",
        "8",
        "-row-mt",
        "1",
        "-threads",
        "4",
        "-g",
        "48",
        "-b:v",
        "4M",
        "-movflags",
        "+faststart",
        "video.mp4",
        cwd=folder,
    )
    _ffmpeg(*_tone(440, 20), "-c:a", "aac", "audio.mp4", cwd=folder)
    if case == "alternate":
        _ffmpeg(
            "-i",
            "video.mp4",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-threads",
            "4",
            "-movflags",
            "+faststart",
            "alternate.mp4",
            cwd=folder,
        )
    if case in {"alternate", "av1", "downgrade"}:
        _ffmpeg(
            "-i",
            "video.mp4",
            "-vf",
            "scale=1920:1080",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-threads",
            "4",
            "low.mp4",
            cwd=folder,
        )
    lookups = Counter()
    requests = Counter()
    bad_headers = []
    entered, release, finished = Event(), Event(), Event()

    class Files(RangesHandler):
        def do_GET(self):
            path, _, key = self.path.partition("?")
            requests[path, key] += 1
            if self.headers.get("X-Test-Source") != key:
                bad_headers.append(key)
                return self.send_error(400)
            if path in {"/unavailable.mp4", "/denied.mp4"}:
                return self.send_error(403)
            if path == "/video.mp4" and (
                (case in {"cancel", "renew"} and key == "right1")
                or (
                    case in {"alternate", "av1", "downgrade", "retries"}
                    and key.startswith("right")
                )
            ):
                return self.send_error(403)
            return super().do_GET()

    base = d.serve(folder, Files)

    def metadata(resolver):
        name = resolver.url.rsplit("/", 1)[1]
        lookups[name] += 1
        key = f"{name}{lookups[name]}"
        if case == "cancel" and key == "right2":
            entered.set()
            if not release.wait(10):
                raise TimeoutError
            finished.set()
        common = {
            "protocol": "http",
            "container": "mp4_dash",
            "ext": "mp4",
            "http_headers": {"X-Test-Source": key},
            "downloader_options": {"http_chunk_size": 262144},
        }
        info = {
            "id": name,
            "title": name,
            "duration": 20,
            "is_live": False,
            "extractor": "youtube",
            "extractor_key": "Youtube",
            "formats": [
                {
                    **common,
                    "url": f"{base}/audio.mp4?{key}",
                    "acodec": "mp4a",
                    "vcodec": "none",
                },
                {
                    **common,
                    "url": f"{base}/video.mp4?{key}",
                    "acodec": "none",
                    "vcodec": "vp09",
                    "format_id": "271",
                    "height": 1440,
                    "width": 2560,
                },
            ],
        }

        if case == "sound" and name == "right":
            info["formats"][0]["format_id"] = "140"
            info["formats"].insert(
                1,
                {
                    **info["formats"][0],
                    "format_id": "141",
                    "url": f"{base}/unavailable.mp4?{key}",
                },
            )
            # The backup only appears on renewal. Give each track a
            # distinct name so the proxy can also renew the failed one.
            info["formats"][1]["tbr"] = 256
            if key == "right1":
                info["formats"].pop(0)
        primary = info["formats"][-1]
        if case == "rotate" and name == "right":
            # Only VP9 is available. The two refused formats are metadata only.
            info["formats"].insert(
                1,
                {
                    **primary,
                    "format_id": "299",
                    "vcodec": "avc1",
                    "url": f"{base}/denied.mp4?{key}",
                },
            )
            info["formats"].append(
                {
                    **primary,
                    "format_id": "400",
                    "vcodec": "av01",
                    "url": f"{base}/unavailable.mp4?{key}",
                }
            )
        if case == "av1" and name == "right":
            # Only the refused requests use synthetic AV1 labels.
            primary.update(format_id="400", vcodec="av01")
        if case == "alternate":
            info["formats"].insert(
                1,
                {
                    **primary,
                    "format_id": "99",
                    "vcodec": "avc1",
                    "url": f"{base}/alternate.mp4?{key}",
                },
            )
        if case in {"alternate", "av1", "downgrade"}:
            info["formats"].insert(
                1,
                {
                    **primary,
                    "height": 1080,
                    "width": 1920,
                    "format_id": "137",
                    "vcodec": "avc1",
                    "url": f"{base}/low.mp4?{key}",
                },
            )
        if case == "downgrade":
            info["formats"].insert(
                1,
                {
                    **info["formats"][1],
                    "format_id": "248",
                    "vcodec": "vp09",
                    "url": f"{base}/unavailable.mp4?{key}",
                },
            )
        if case == "av1" and name == "right":
            info["formats"].insert(
                2,
                {
                    **info["formats"][1],
                    "format_id": "399",
                    "vcodec": "av01",
                    "url": f"{base}/unavailable.mp4?{key}",
                },
            )
        return info

    with (
        patch(
            "gridplayer.utils.url_resolve.url_resolve._pick_resolvers",
            return_value=[(URLResolver.YT_DLP, YoutubeDLResolver)],
        ),
        patch.object(YoutubeDLResolver, "_read_info", metadata),
    ):
        d.open(base + "/left", base + "/right")
        left = d.wait_for_cell("/left")
        right = d.cell("/right")
        if case == "cancel":
            before = left.time
            try:
                d.wait_until(entered.is_set, "renewal started", 5)
                d.act(right, "Close")
                d.wait_until(lambda: len(d.cells) == 1, "closed during renewal", 5)
            finally:
                release.set()
            d.wait_until(finished.is_set, "late response returned")
            d.pump(1)
            d.check(
                "only healthy tile remains",
                len(d.cells) == 1 and left.is_playable and left.time > before,
            )
            return
        if case == "sound":
            d.wait_until(
                lambda: (
                    right.is_error
                    or (
                        requests["/audio.mp4", "right2"]
                        and right.is_playable
                        and right.video_driver.media.cur_audio_track is not None
                    )
                ),
                "renewed audio settled",
            )
        else:
            d.wait_until(
                lambda: right.is_playable or right.is_error, "second tile settled"
            )
        d.check("headers match each generation", not bad_headers, bad_headers)
        if case == "retries":
            d.check(
                "persistent refusal",
                right.is_error and "403" in str(right.status.last_error.code),
            )
            d.check(
                "one new lookup and one renewal per attempt",
                lookups == {"left": 1, "right": 8},
                dict(lookups),
            )
            d.check(
                "no old URL reused",
                all(requests["/video.mp4", f"right{i}"] == 1 for i in range(1, 9)),
            )
            d.check("neighbor still advancing", left.is_playable and left.time > 5000)
            return
        if not d.check("second tile plays", right.is_playable, dict(lookups)):
            return
        starts = left.time, right.time
        d.wait_until(
            lambda: left.time > starts[0] + 2000 and right.time > starts[1] + 2000,
            "both clocks advance",
        )
        before = left.time
        right.seek(12000)
        d.wait_until(
            lambda: 12500 < right.time < 15500 and left.time > before + 300,
            "forward seek and neighbor",
        )
        right.seek(4000)
        d.wait_until(lambda: 4500 < right.time < 7000, "backward seek")
        for tile in (left, right):
            media = tile.video_driver.media
            size = media.cur_video_track.video_dimensions
            lower = case in {"av1", "downgrade"} and tile is right
            expected = (1920, 1080) if lower else (2560, 1440)
            d.check("decoded dimensions", tuple(size) == expected, size)
            d.check("separate sound selected", media.cur_audio_track is not None)
        d.check(
            "lookup counts",
            lookups == {"left": 1, "right": {"clean": 1, "rotate": 4}.get(case, 2)},
            dict(lookups),
        )
        if case == "rotate":
            d.check("first alternate denied", requests["/denied.mp4", "right2"] > 0)
            d.check("next retry selected VP9", requests["/video.mp4", "right4"] > 0)
        elif case == "sound":
            d.check(
                "audio refused then renewed",
                all(requests["/unavailable.mp4", key] for key in ("right1", "right2")),
            )
            d.check(
                "alternate audio opened",
                requests["/audio.mp4", "right2"] > 0,
            )
            d.check("only sound failed", right.stream.refused_track == "audio")
        elif case != "clean":
            d.check(
                "video refused then renewed",
                requests["/video.mp4", "right1"] == 1
                and requests["/video.mp4", "right2"] > 0,
            )
        if case == "alternate":
            d.check(
                "refreshed alternate requested",
                requests["/alternate.mp4", "right2"] > 0,
            )
            dialog = PlaybackDialog(right)
            report = json.loads(dialog.report)
            dialog.close()
            d.check(
                "refusal and replacement identified",
                report.get("refused_format") == "271"
                and report.get("selected_format") == "99"
                and report.get("selected_codec") == "avc1"
                and report.get("renewal_result") == "Refreshed formats",
                report,
            )
            d.check("no downgrade", not any(path == "/low.mp4" for path, _ in requests))
        if case == "downgrade":
            d.check("preferred 1080p requested", requests["/low.mp4", "right2"] > 0)
            d.check(
                "skipped unavailable format",
                not any(path == "/unavailable.mp4" for path, _ in requests),
            )
        if case == "av1":
            d.check(
                "one refused 1080p AV1 request",
                requests["/unavailable.mp4", "right2"] == 1,
            )
            d.check("1080p H.264 fallback plays", requests["/low.mp4", "right2"] > 0)
            dialog = PlaybackDialog(right)
            report = json.loads(dialog.report)
            dialog.close()
            d.check(
                "initial refusal and final selection",
                report.get("refused_format") == "400"
                and report.get("selected_format") == "137",
                report,
            )
        d.check("headers valid through seeks", not bad_headers, bad_headers)
