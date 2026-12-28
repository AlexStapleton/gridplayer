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


def test_windows_gpu_query_shares_buffers_and_filters_other_processes(mocker):
    import ctypes as ct

    from gridplayer.utils import performance

    pdh = mocker.Mock()
    mocker.patch.object(performance, "sys", NS(platform="win32"))
    mocker.patch.object(ct, "windll", NS(pdh=pdh), create=True)

    def open_query(_source, _user, query):
        query._obj.value = 1
        return 0

    def add_counter(_query, path, _user, counter):
        if "Dedicated" in path:
            return 1  # Optional counter missing on this machine
        counter._obj.value = 2 if "Shared" in path else 1
        return 0

    def item(pid, value, status=0):
        return CounterItem(
            f"pid_{pid}_luid_0_phys_0", CounterValue(status, value * 2**20)
        )

    engines = (CounterItem * 1)(
        CounterItem("pid_4_luid_1_engtype_3D", CounterValue(0, 32))
    )
    memory = (CounterItem * 6)(
        item(4, 200),
        item(5, 10),
        item(6, 80),
        item(4, 7, 2),
        item(4, -1),
        item(4, float("nan")),
    )

    def read(counter, _flags, size, count, buf):
        entries = memory if counter.value == 2 else engines
        if size._obj.value < ct.sizeof(entries):
            size._obj.value = ct.sizeof(entries)
            return -2147481646  # PDH_MORE_DATA
        ct.memmove(buf, entries, ct.sizeof(entries))
        count._obj.value = len(entries)
        return 0

    pdh.PdhOpenQueryW.side_effect = open_query
    pdh.PdhAddEnglishCounterW.side_effect = add_counter
    pdh.PdhCollectQueryData.return_value = 0
    pdh.PdhGetFormattedCounterArrayW.side_effect = read
    gpu = performance.GPU()
    expected = {"gpu_shared_mib": 210, "gpu_3d_percent": 32}
    assert gpu.read({"4", "5"}) == expected
    assert gpu.read({"4", "5"}) == expected
    assert pdh.PdhCollectQueryData.call_count == 2
    assert pdh.PdhGetFormattedCounterArrayW.call_count == 6
    gpu.close()
    gpu.close()
    pdh.PdhCloseQuery.assert_called_once()
    assert not gpu.buffers
    assert gpu.read({"4"}) == {}


def test_process_tree_memory_handles_and_peaks(mocker):
    from gridplayer.utils import performance

    def process(pid):
        proc = mocker.MagicMock(pid=pid)
        proc.cpu_times.return_value = NS(user=0, system=0)
        proc.memory_info.return_value = NS(rss=100 * 2**20, private=pid * 2**20)
        proc.num_handles.return_value = pid
        proc.name.return_value = "gridplayer"
        return proc

    root, child = process(10), process(3)
    root.children.return_value = [child]
    mocker.patch.object(performance.psutil, "Process", return_value=root)
    mocker.patch.object(performance, "GPU").return_value.read.return_value = {}
    monitor = performance.Monitor()
    first = monitor.sample()
    assert first["private_mib"] == 13
    assert first["handles"] == 13
    assert first["rss_mib"] == 200
    child.memory_info.side_effect = performance.psutil.NoSuchProcess(3)
    last = monitor.sample()
    assert "private_mib" not in last
    assert "handles" not in last
    first["gpu_dedicated_mib"] = 0
    first["gpu_shared_mib"] = 70
    last["gpu_shared_mib"] = 35
    summary = summarize([{"resources": r, "tiles": []} for r in (first, last)])
    assert summary["peak_private_mib"] == 13
    assert summary["peak_handles"] == 13
    assert summary["peak_gpu_shared_mib"] == 70
    assert summary["peak_gpu_dedicated_mib"] == 0
