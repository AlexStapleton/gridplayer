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


def test_report_only_exports_known_fields_and_values():
    import json

    from gridplayer.dialogs.playback_stats import safe_report

    secret = "https://user:secret@example.org/clip?token=secret"
    values = {
        "attempts": ["Playwright", secret, "Direct"],
        "decoder": "d3d11va",
        "format": "GIF",
        "response": "image/gif;token=secret",
        "url": secret,
        "headers": {"Cookie": "secret", "Authorization": "Bearer secret"},
        "environment": {"PATH": "secret"},
        "height": secret,
        "stream": secret,
        "fallback": secret,
        "rule": 1,
        "audio": 0,
    }
    assert json.loads(safe_report(values)) == {
        "attempts": ["Playwright", "Direct"],
        "decoder": "d3d11va",
        "format": "GIF",
        "rule": 1,
        "audio": 0,
    }


def test_repeated_overload_cools_down_before_upgrading_again():
    pressure = QualityPressure(limit=360)
    for delay in (15, 30, 60, 60):
        for _ in range(delay - 1):
            assert not pressure.update(0, False, (360, 720), 360)
        assert pressure.update(0, False, (360, 720), 360)
        assert pressure.limit == 0
        for _ in range(3):
            pressure.update(None, True, (360, 720), 720)
        assert pressure.limit == 360


def test_startup_refusal_report_only_exports_track_and_numeric_heights():
    import json

    from gridplayer.dialogs.playback_stats import safe_report

    fields = {
        "refused_track": "video",
        "refused_height": 1440,
        "selected_height": 1080,
        "fallback": "Lower quality after HTTP 403",
    }
    assert json.loads(safe_report(fields)) == {**fields, "attempts": []}
    assert json.loads(safe_report(dict.fromkeys(fields, "private"))) == {"attempts": []}


def test_youtube_report_limits_formats_to_codec_names_and_numeric_itags():
    import json

    from gridplayer.dialogs.playback_stats import safe_report

    fields = {
        "selected_codec": "avc1",
        "refused_codec": "vp09",
        "refused_format": "271",
        "selected_format": "137",
        "lookup_number": 4,
        "renewal_result": "Refreshed formats",
        "fallback": "Same resolution after HTTP 403",
    }
    assert json.loads(safe_report(fields)) == {**fields, "attempts": []}
    assert json.loads(safe_report(dict.fromkeys(fields, "https://private/?token"))) == {
        "attempts": []
    }


def test_final_youtube_failure_is_separate_from_original_refusal():
    from gridplayer.dialogs.playback_stats import safe_fields

    fields = {
        "tile_number": 4,
        "lookup_number": 12,
        "refused_status": 403,
        "refused_track": "video",
        "failed_status": 404,
        "failed_track": "audio",
    }
    assert safe_fields(fields) == {**fields, "attempts": []}
    assert safe_fields(dict.fromkeys(fields, "private")) == {"attempts": []}
