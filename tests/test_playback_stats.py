from gridplayer.models.playback_stats import PlaybackStats, QualityPressure


def test_optional_mpv_fields():
    assert PlaybackStats.from_mpv("d3d11va|2|3|1.5") == PlaybackStats("d3d11va", 5, 1.5)
    assert PlaybackStats.from_mpv("no||0|") == PlaybackStats("no", 0)
    assert PlaybackStats.from_mpv(None) == PlaybackStats()


def test_sustained_drops_lower_one_step_and_recover_gradually():
    pressure = QualityPressure()
    heights = (360, 540, 720)
    for playing, limit in ((720, 540), (540, 360)):
        for count in (0, 4, 8):
            assert not pressure.update(count, False, heights, playing)
        assert pressure.update(12, False, heights, playing)
        assert pressure.limit == limit
    for playing, limit in ((360, 540), (540, 0)):
        for _ in range(14):
            assert not pressure.update(0, False, heights, playing)
        assert pressure.update(0, False, heights, playing)
        assert pressure.limit == limit


def test_stalls_without_frame_counters_and_interrupted_samples():
    pressure = QualityPressure()
    for waiting in (True, True, False, True, True):
        assert not pressure.update(None, waiting, [180, 360], 360)
    assert pressure.update(None, True, [180, 360], 360)
    assert pressure.limit == 180
