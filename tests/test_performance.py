import json
from types import SimpleNamespace as NS

import pytest

from gridplayer.dialogs.performance import summarize, tile_report
from gridplayer.main.self_check import _check_performance
from gridplayer.models import performance as policy
from gridplayer.models.stream import Stream, Streams
from gridplayer.params.static import MpvPictureQuality
from gridplayer.utils.checkup import CheckStatus
from gridplayer.utils.performance import CounterItem, CounterValue, engine_usage


@pytest.mark.parametrize(
    ("name", "profile"),
    [
        ("Intel(R) UHD Graphics 620", "balanced"),
        ("NVIDIA GeForce RTX 5070 Ti", "quality"),
        ("NVIDIA RTX 5070", "custom"),
        ("Intel HD 620", "custom"),
    ],
)
def test_auto_profile(monkeypatch, name, profile):
    monkeypatch.setattr(policy, "adapters", lambda: (name,))
    assert policy.effective("automatic") == profile
    assert policy.effective("custom") == "custom"


def test_caps_and_scaling():
    assert policy.height_limit("balanced", 0, 0) == 1080
    assert policy.height_limit("efficiency", 1080, 0) == 720
    assert policy.height_limit("efficiency", 480, 0) == 480
    assert policy.height_limit("quality", 720, 360) == 360
    assert policy.height_limit("custom", 0, 0) == 0
    assert policy.target_height("quality", 720) == 1080
    assert policy.target_height("quality", 2160) == 2160
    assert (
        policy.picture_quality("efficiency", MpvPictureQuality.AUTO)
        == MpvPictureQuality.FAST
    )
    assert (
        policy.picture_quality("efficiency", MpvPictureQuality.HIGH)
        == MpvPictureQuality.HIGH
    )


def test_uhd_prefers_hardware_codec_only_when_available(monkeypatch):
    monkeypatch.setattr(policy, "hardware", lambda: "UHD 620")
    ladder = Streams(
        {
            key: Stream("url", "http", video_codec=codec)
            for key, codec in (
                ("360p", "av01"),
                ("720p", "av01"),
                ("720p AVC", "avc1"),
                ("1440p", "vp09"),
            )
        }
    )
    assert policy.fit(ladder, "automatic", 540, 720)[0] == "720p AVC"
    assert policy.fit(ladder, "custom", 540, 720)[0] == "720p"
    assert policy.fit(ladder, "balanced", 300, 360)[0] == "360p"
    assert ladder.by_quality("720p")[1].video_codec == "av01"
    monkeypatch.setattr(policy, "hardware", lambda: "RTX 5070 Ti")
    assert policy.fit(ladder, "automatic", 460, 0)[0] == "720p"


def test_gpu_only_counts_own_pids_and_busiest_engine():
    def item(pid, engine, value, status=0):
        return CounterItem(
            f"pid_{pid}_luid_123_phys_0_eng_{engine}", CounterValue(status, value)
        )

    items = [
        item(3, "1_engtype_VideoDecode", 30),
        item(4, "1_engtype_VideoDecode", 12),
        item(4, "2_engtype_VideoDecode", 22),
        item(5, "1_engtype_VideoDecode", 55),
        item(4, "3_engtype_3D", 7, 1),
        item(4, "3_engtype_3D", 80, 2),
    ]
    assert engine_usage(items, {"3", "4"}) == {
        "gpu_videodecode_percent": 42,
        "gpu_3d_percent": 7,
    }
    assert not engine_usage(items, {"6"})


def test_summary_ignores_unavailable_counts_and_handles_resets():
    samples = [
        {"resources": {"cpu_percent": 10 * i}, "tiles": [{"drops": n}]}
        for i, n in enumerate((5, 10, 2, 4))
    ]
    assert summarize(samples) == {"cpu_percent": 15, "drops": 9}


def test_tile_never_exports_source_or_assumes_hardware():
    secret = "signed-url"
    frame = NS(
        media_lib=NS(name="VLC"),
        video_driver=NS(playback_stats=lambda: NS(decoder=None, dropped=1)),
        media=NS(cur_video_track=NS(codec=secret, video_dimensions=(800, 600), fps=25)),
    )
    block = NS(
        buffering=NS(stalls=0, is_waiting=False),
        stream=NS(first_frame_ms=20, pane_height_px=300, pressure_limit=0),
        recovery=NS(is_reconnecting=False, retries=1),
        sync=NS(is_held=False),
        is_stopped=False,
        is_error=False,
        video_driver=frame,
        is_video_initialized=True,
        video_params=NS(uri=secret, is_paused=False),
    )
    report = tile_report(block)
    assert "decoder" not in report
    assert secret not in json.dumps(report)
    assert report["player"] == "VLC"
    assert report["video_height"] == 600
    assert report["state"] == "playing"
    block.stream.pressure_limit = 360
    assert tile_report(block)["state"] == "reduced"
    block.buffering.is_waiting = True
    assert tile_report(block)["state"] == "buffering"
    block.recovery.is_reconnecting = True
    assert tile_report(block)["state"] == "retry"


def test_resource_check():
    assert _check_performance().status == CheckStatus.PASSED
