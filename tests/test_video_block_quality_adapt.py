"""Following the pane's size with the stream quality, once it has settled."""

import logging
from functools import partial
from unittest.mock import Mock

import pytest
from PyQt6.QtCore import QSettings
from PyQt6.QtWidgets import QApplication

from gridplayer.models.stream import (
    STREAM_QUALITY_AUDIO_ONLY,
    STREAM_QUALITY_AUTO,
    STREAM_QUALITY_BEST,
    Stream,
    Streams,
)
from gridplayer.models.video import Video
from gridplayer.settings import Settings
from gridplayer.widgets.video_block_stream import StreamControl
from gridplayer.widgets.video_frame_base import VideoFrameBase


@pytest.fixture(scope="module", autouse=True)
def _qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _isolated_settings(tmp_path):
    settings = Settings()
    settings.settings = QSettings(
        str(tmp_path / "test.ini"), QSettings.Format.IniFormat
    )


def _streams(with_audio=False, audio_name="Audio 129kbps"):
    streams = {
        quality: Stream(url=f"http://host/{quality}", protocol="http")
        for quality in ("360p", "720p", "1080p")
    }

    if with_audio:
        streams[audio_name] = Stream(
            url="http://host/audio", protocol="http", is_audio_only=True
        )

    return Streams(streams)


DELAY_MS = 15000


@pytest.fixture(autouse=True)
def _timers(mocker):
    # a stand-in block is no QObject for the part's timers to belong to,
    # and what matters is only whether they were started or stopped
    mocker.patch(
        "gridplayer.widgets.video_block_stream.QTimer",
        side_effect=lambda *args, **kwargs: Mock(),
    )


def _block(mocker, quality=STREAM_QUALITY_AUTO, playing="360p", pane_height=300):
    block = mocker.Mock()
    block._log = logging.getLogger("test")
    block.is_closing = False
    block.is_error = False
    block._is_state_change_in_progress = False
    block._item_headers = {}
    block.driver_class = VideoFrameBase
    # these streams name no language, so the ladder is all of them
    block.streams = _streams()
    block.height.return_value = pane_height
    block.devicePixelRatioF.return_value = 1.0
    block.video_params = Video(uri="http://example.com/a.mp4")
    block.video_params.stream_quality = quality
    block.video_params.quality_adapt_delay_sec = DELAY_MS // 1000

    block.stream = StreamControl(block)
    block.stream._quality_playing = playing
    return block


def _adapting(mocker, **kwargs):
    """A block whose next load is only recorded, for what adapting asks."""

    block = _block(mocker, **kwargs)
    mocker.patch.object(block.stream, "load_quality")
    return block


def test_the_delay_is_taken_from_the_video_in_milliseconds(mocker):
    block = _block(mocker)
    block.video_params.quality_adapt_delay_sec = 20

    assert block.stream._adapt_delay_ms == 20000


def test_a_new_delay_restarts_a_pane_that_is_already_waiting(mocker):
    block = _block(mocker)
    block.stream._adapt_timer.isActive.return_value = True

    block.stream.set_adapt_delay(30)

    assert block.video_params.quality_adapt_delay_sec == 30
    block.stream._adapt_timer.start.assert_called_once_with(30000)


def test_a_new_delay_does_not_start_a_pane_that_was_not_waiting(mocker):
    block = _block(mocker)
    block.stream._adapt_timer.isActive.return_value = False

    block.stream.set_adapt_delay(30)

    assert block.video_params.quality_adapt_delay_sec == 30
    block.stream._adapt_timer.start.assert_not_called()


def test_a_resize_starts_the_wait_before_anything_is_switched(mocker):
    block = _block(mocker)

    block.stream.schedule_adapt()

    block.stream._adapt_timer.start.assert_called_once_with(DELAY_MS)


def test_a_pane_on_a_rung_the_user_picked_is_left_alone(mocker):
    block = _block(mocker, quality="1080p")

    block.stream.schedule_adapt()

    block.stream._adapt_timer.start.assert_not_called()


def test_a_pane_with_nothing_playing_has_no_ladder_to_move_on(mocker):
    block = _block(mocker)
    block.streams = Streams()

    block.stream.schedule_adapt()

    block.stream._adapt_timer.start.assert_not_called()


def test_the_pane_is_measured_in_the_pixels_the_screen_has(mocker):
    block = _block(mocker, pane_height=300)
    block.devicePixelRatioF.return_value = 2.0

    assert block.stream.pane_height_px == 600


def test_a_settled_pane_switches_to_the_rung_that_now_fits(mocker):
    block = _adapting(mocker, playing="360p", pane_height=700)

    block.stream._adapt()

    block.reset.assert_called_once()
    block.stream.load_quality.assert_called_once_with(STREAM_QUALITY_AUTO)


def test_a_pane_that_still_fits_its_rung_is_not_reloaded(mocker):
    block = _adapting(mocker, playing="360p", pane_height=300)

    block.stream._adapt()

    block.reset.assert_not_called()
    block.stream.load_quality.assert_not_called()


def test_a_pane_in_the_middle_of_loading_is_asked_again_later(mocker):
    block = _adapting(mocker, playing="360p", pane_height=700)
    block._is_state_change_in_progress = True

    block.stream._adapt()

    block.stream.load_quality.assert_not_called()
    block.stream._adapt_timer.start.assert_called_once_with(DELAY_MS)


def test_a_failing_pane_is_left_to_the_retry_timer(mocker):
    block = _adapting(mocker, playing="360p", pane_height=700)
    block.is_error = True

    block.stream._adapt()

    block.stream.load_quality.assert_not_called()
    block.stream._adapt_timer.start.assert_not_called()


def test_a_closing_pane_does_not_start_loading_a_new_stream(mocker):
    block = _adapting(mocker, playing="360p", pane_height=700)
    block.is_closing = True

    block.stream._adapt()

    block.stream.load_quality.assert_not_called()


def test_quality_replacement_releases_only_previous_proxy_urls(mocker):
    block = _block(mocker)
    commands = block._ctx.commands
    commands.add_stream.side_effect = ["first", "second"]
    block.stream.load_quality("360p")
    block.stream.load_quality("720p")
    commands.release_stream.assert_called_once_with("first")
    assert block.stream._proxied_urls == ("second",)
    block.stream.release_streams()
    assert commands.release_stream.call_count == 2
    commands.release_stream.assert_called_with("second")


def test_auto_survives_the_rung_it_picked(mocker):
    block = _block(mocker, pane_height=700)

    block.stream.load_quality(STREAM_QUALITY_AUTO)

    assert block.video_params.stream_quality == STREAM_QUALITY_AUTO
    assert block.stream.quality_playing == "720p"


def test_a_rung_picked_by_hand_is_recorded_as_the_choice(mocker):
    block = _block(mocker)

    block.stream.load_quality("720p")

    assert block.video_params.stream_quality == "720p"
    assert block.stream.quality_playing == "720p"


def test_best_survives_the_rung_it_picked(mocker):
    block = _block(mocker)

    block.stream.load_quality(STREAM_QUALITY_BEST)

    assert block.video_params.stream_quality == STREAM_QUALITY_BEST
    assert block.stream.quality_playing == "1080p"


def test_audio_only_survives_the_rung_it_picked(mocker):
    block = _block(mocker)
    block.streams = _streams(with_audio=True)

    block.stream.load_quality(STREAM_QUALITY_AUDIO_ONLY)

    assert block.video_params.stream_quality == STREAM_QUALITY_AUDIO_ONLY
    assert block.stream.quality_playing == "Audio 129kbps"


def test_best_is_asked_again_of_a_ladder_that_has_since_changed(mocker):
    """The point of keeping the instruction rather than the rung it named.

    A service renames and drops formats between one resolve and the next,
    and a rung name that is no longer on the ladder falls through to
    whatever _guess_quality can make of it.
    """

    block = _block(mocker)

    block.stream.load_quality(STREAM_QUALITY_BEST)

    block.streams = Streams(
        {
            quality: Stream(url=f"http://host/{quality}", protocol="http")
            for quality in ("480p", "1440p")
        }
    )

    block.stream.load_quality(block.video_params.stream_quality)

    assert block.stream.quality_playing == "1440p"


def test_audio_only_is_not_answered_with_video_after_a_reload(mocker):
    """The same, where falling back to the best rung is a mode change.

    An audio-only pane whose format name went missing used to come back
    playing video, which is not a worse answer to the question but an
    answer to a different one.
    """

    block = _block(mocker)
    block.streams = _streams(with_audio=True)

    block.stream.load_quality(STREAM_QUALITY_AUDIO_ONLY)

    block.streams = _streams(with_audio=True, audio_name="Audio 92kbps [opus]")

    block.stream.load_quality(block.video_params.stream_quality)

    assert block.stream.quality_playing == "Audio 92kbps [opus]"


def _adapt_delay_action(stream_quality, delay_txt="15 second(s)"):
    """Build the submenu entry the way the action manager really does."""

    from gridplayer.player.manager import Commands
    from gridplayer.player.managers.actions import ActionsManager
    from gridplayer.player.managers.active_block import (
        _quality_adapt_delay_menu_item,
    )

    commands = Commands()
    commands.update(
        {
            "active": lambda name: delay_txt,
            "is_active_param_set_to": lambda attr, value: stream_quality == value,
        }
    )

    manager = Mock(spec=ActionsManager)
    manager._ctx = Mock()
    manager._ctx.commands = commands
    manager.parent = Mock(return_value=None)
    manager._map_dynamic_functions = partial(
        ActionsManager._map_dynamic_functions, manager
    )

    return ActionsManager._make_action(manager, _quality_adapt_delay_menu_item())


def test_the_delay_entry_spells_out_the_wait_it_is_set_to():
    action = _adapt_delay_action(STREAM_QUALITY_AUTO)
    action.adapt()

    assert action.text() == "Adapt after: 15 second(s)"
    assert action.is_skipped is False


def test_the_delay_entry_stays_out_of_sight_on_a_hand_picked_rung():
    assert _adapt_delay_action("1080p").is_skipped is True


def test_the_status_names_the_stream_picked_out_of_several(mocker):
    block = _block(mocker, playing="720p")

    assert block.stream.quality_detail() == "720p"


def test_the_status_names_no_stream_where_there_was_only_one(mocker):
    block = _block(mocker, playing="generic")
    block.streams = Streams(
        {"generic": Stream(url="http://host/a.mp4", protocol="direct")}
    )

    assert block.stream.quality_detail() == ""


@pytest.mark.parametrize(
    ("quality", "said"),
    [
        ("1080p60 [vp9] (video only)", "1080p60"),
        ("720p (English) [avc1]", "720p"),
        ("1080p", "1080p"),
        ("9300k", "9300k"),
        ("hls-2 [avc1]", "hls-2 [avc1]"),
        ("Audio 129kbps [opus]", "Audio 129kbps [opus]"),
    ],
)
def test_the_status_says_a_stream_by_its_size_alone(mocker, quality, said):
    block = _block(mocker, playing=quality)

    assert block.stream.quality_detail() == said


def test_browser_diagnostics_follow_tile_and_quality(mocker, caplog):
    block = _block(mocker, pane_height=350)
    block.devicePixelRatioF.return_value = 2.0
    block.stream.browser_source = "HLS"

    with caplog.at_level(logging.INFO, logger="test"):
        block.stream.load_quality(STREAM_QUALITY_AUTO)
        assert block.stream.quality_detail() == "Playwright · HLS · 720p"
        block.stream.load_quality("360p")

    assert block.stream.quality_detail() == "Playwright · HLS · 360p"
    assert "tile_height=700 auto=True limit=0 renditions=3" in caplog.text
    assert "tile_height=700 auto=False limit=0 renditions=3" in caplog.text
    assert "http://" not in caplog.text


def test_local_ceiling_on_load_and_resize_keeps_manual_choices(mocker):
    block = _block(mocker, pane_height=800)
    Settings().set("streaming/auto_max_height", 720)
    block.stream.load_quality(STREAM_QUALITY_AUTO)
    assert block.stream.quality_playing == "720p"
    block.height.return_value = 1200
    block.stream._adapt()
    block.reset.assert_not_called()
    block.stream.load_quality(STREAM_QUALITY_BEST)
    assert block.stream.quality_playing == "1080p"
    block.stream.load_quality("1080p")
    assert block.stream.quality_playing == "1080p"


def test_removing_ceiling_restores_auto(mocker):
    block = _adapting(mocker, playing="720p", pane_height=1000)
    Settings().set("streaming/auto_max_height", 720)
    block.stream._adapt()
    block.stream.load_quality.assert_not_called()
    Settings().reset("streaming/auto_max_height")
    block.stream._adapt()
    block.stream.load_quality.assert_called_once_with(STREAM_QUALITY_AUTO)


def test_live_limit_respects_physical_pane_height(mocker):
    block = _block(mocker, pane_height=500)
    block.devicePixelRatioF.return_value = 2.0
    assert block.stream._live_height_cap(True, 720) == 720
    assert block.stream._live_height_cap(True, 1440) == 1000
    assert block.stream._live_height_cap(False, 720) == 0
    block.height.return_value = 0
    assert block.stream._live_height_cap(True, 360) == 360


@pytest.mark.parametrize(
    "quality", [STREAM_QUALITY_BEST, STREAM_QUALITY_AUDIO_ONLY, "720p"]
)
def test_pressure_only_polls_auto(mocker, quality):
    Settings().set("streaming/auto_pressure", True)
    block = _block(mocker, quality=quality)
    block.stream.watch_pressure()
    block.stream._pressure_timer.start.assert_not_called()


def test_pressure_cannot_raise_the_fixed_ceiling(mocker):
    Settings().set("streaming/auto_pressure", True)
    Settings().set("streaming/auto_max_height", 720)
    block = _block(mocker)
    stream = block.stream
    stream.watch_pressure()
    stream._pressure_timer.start.assert_called_once_with(2000)
    stream._pressure.limit = 1080
    assert stream.auto_height_limit == 720
    stream._pressure.limit = 360
    assert stream.auto_height_limit == 360
    Settings().set("streaming/auto_pressure", False)
    stream.watch_pressure()
    assert stream.auto_height_limit == 720
    stream._pressure_timer.stop.assert_called()


def test_closing_a_tile_skips_sampling_and_clears_warnings(mocker):
    block = _block(mocker)
    block.is_closing = True
    block.stream._pressure.busy = 2
    block.stream._sample_pressure()
    block.video_driver.video_driver.playback_stats.assert_not_called()
    assert block.stream._pressure.busy == 0


def test_duplicate_sizes_do_not_need_a_pressure_timer(mocker):
    Settings().set("streaming/auto_pressure", True)
    block = _block(mocker)
    block.streams = Streams(
        {
            name: Stream(url="http://host/a", protocol="http")
            for name in ("360p AVC", "360p VP9")
        }
    )
    block.stream.watch_pressure()
    block.stream._pressure_timer.start.assert_not_called()


def test_remember_playwright_is_exact_and_retry_is_scoped_to_page(mocker):
    from gridplayer.params.static import URLResolver

    block = _block(mocker)
    stream = block.stream
    page = str(block.video_params.uri)
    stream.remember_browser("other.example")
    block.reload.assert_not_called()
    stream.remember_browser("example.com")
    block.reload.assert_called_once()
    rules = Settings().get("streaming/resolver_patterns")
    assert rules.get_resolver(page) == URLResolver.BROWSER
    assert rules.get_resolver("https://cdn.example.com/test") != URLResolver.BROWSER
    stream.begin_resolution(page)
    assert stream.forced == URLResolver.BROWSER
    stream.begin_resolution(page)
    assert stream.forced is None
    assert stream.rule_number == 1
    stream.retry_with(URLResolver.DIRECT)
    stream.begin_resolution("https://other.example/")
    assert stream.forced is None
    assert Settings().get("streaming/resolver_patterns") == rules


def test_auto_feed_is_bounded_and_never_overrides_a_pin(mocker):
    from gridplayer.utils.url_resolve.static import ResolvedVideo

    block = _block(mocker)
    block.is_stopped = False
    block.status.last_error = None
    stream = block.stream
    page = str(block.video_params.uri)
    stream.begin_resolution(page)
    stream.feed_for(page)
    video = ResolvedVideo(
        page,
        True,
        _streams(),
        browser_source="HLS",
        browser_feed="first",
        browser_alternates=("second", "third"),
    )
    stream.browser_resolved(video)
    stream.selected_feed = "first"
    assert not stream.try_next_feed()
    stream.selected_feed = ""
    for key in ("second", "third"):
        assert stream.try_next_feed()
        stream.begin_resolution(page)
        assert stream.feed_for(page) == key
        assert not stream.selected_feed
        stream.browser_resolved(video)
    assert not stream.try_next_feed()
    assert block.reload.call_count == 2
    stream.begin_resolution(page)
    assert not stream.feed_for(page)


def test_profile_applies_to_physical_pixels_and_leaves_manual_alone(mocker):
    block = _block(mocker, pane_height=300)
    block.devicePixelRatioF.return_value = 2.0
    Settings().set("streaming/performance_profile", "quality")
    block.stream.load_quality(STREAM_QUALITY_AUTO)
    assert block.stream.quality_playing == "1080p"
    assert block.stream._live_height_cap(True) == 900
    Settings().set("streaming/performance_profile", "efficiency")
    block.stream._adapt()
    assert block.stream.quality_playing == "720p"
    block.stream.load_quality("1080p")
    block.stream._adapt()
    assert block.stream.quality_playing == "1080p"


def _refused(mocker, quality=STREAM_QUALITY_BEST, status=403, sound=False):
    from gridplayer.utils.video_errors import ProxyFailure

    block = _block(mocker, quality=quality, playing="1440p", pane_height=1440)
    block.youtube_id = "local-video"
    block.is_live = block.is_stopped = False
    block.streams["1440p"] = Stream(url="http://host/high", protocol="http")
    stream = block.stream
    stream.transport = "http_hls"
    stream._proxied_urls = ("video", "sound")
    stream._sound_url = "sound"
    failure = ProxyFailure(url="http://example.org/?private=secret", status=status)
    failed = "sound" if sound else "video"
    block._ctx.commands.stream_failure.side_effect = lambda url: (
        failure if url == failed else None
    )
    return block


@pytest.mark.parametrize("quality", [STREAM_QUALITY_BEST, STREAM_QUALITY_AUTO])
def test_startup_refusal_keeps_preference_and_caps_only_this_load(
    mocker, quality, caplog
):
    block = _refused(mocker, quality)
    stream = block.stream
    assert stream.try_startup_alternative()
    assert stream.refused_height == 1440
    assert "trying lower quality height=1080" in caplog.text
    assert stream.refused_track == "video"
    assert "secret" not in caplog.text
    assert stream.quality_playing == "1080p"
    assert block.video_params.stream_quality == quality
    assert not stream.try_startup_alternative()
    block.reset.assert_called_once_with(is_link_kept=True)
    stream.begin_resolution("http://example.com/a.mp4")
    stream.load_quality(quality)
    assert stream.quality_playing == "1440p"
    assert not stream.refused_track
    assert stream.refused_height is None


@pytest.mark.parametrize(
    "case",
    [
        "manual",
        "audio",
        "after_start",
        "live",
        "other",
        "missing",
        "rate_limit",
        "stale",
        "stopped",
        "closing",
    ],
)
def test_no_quality_change_for_unrelated_errors(mocker, case):
    block = _refused(
        mocker,
        quality="1440p" if case == "manual" else STREAM_QUALITY_BEST,
        status=429 if case == "rate_limit" else 403,
        sound=case == "audio",
    )
    stream = block.stream
    if case == "after_start":
        stream.first_frame_ms = 0
    elif case == "other":
        block.youtube_id = None
    elif case == "missing":
        block.streams = Streams({"1440p": block.streams["1440p"]})
    elif case == "stale":
        stream._loaded_at = float("inf")
    elif case in {"live", "stopped", "closing"}:
        setattr(block, "is_" + case, True)
    assert not stream.try_startup_alternative()
    if case == "audio":
        assert stream.refused_track == "audio"
    block.reset.assert_not_called()


@pytest.mark.parametrize("quality", [STREAM_QUALITY_AUTO, STREAM_QUALITY_BEST])
def test_single_same_height_attempt_before_one_lower_quality(mocker, quality):
    from gridplayer.utils.video_errors import ProxyFailure

    block = _refused(mocker, quality)
    stream = block.stream
    renewed = _streams()
    renewed["1440p [avc1]"] = Stream("alternate", "http", video_codec="avc1")
    renewed["1440p"] = Stream("renewed", "http", video_codec="vp09")
    block._ctx.commands.renewed_streams.return_value = renewed
    block._ctx.commands.add_stream.return_value = "video"
    block._ctx.commands.stream_failure.side_effect = lambda url: (
        ProxyFailure(url, status=403) if url == "video" else None
    )
    assert stream.try_startup_alternative()
    assert stream.quality_playing == "1440p [avc1]"
    assert stream.try_startup_alternative()
    assert stream.quality_playing == "1080p"
    assert not stream.try_startup_alternative()
    assert block.reset.call_count == 2
    assert block.video_params.stream_quality == quality


def test_alternate_keeps_selected_sound_and_prefers_supported_codec(mocker):
    mocker.patch("gridplayer.models.performance.hardware", return_value="UHD 620")
    block = _refused(mocker)

    def video(codec, language):
        sound = Stream("audio", "http", language=language, is_audio_only=True)
        return Stream(
            codec, "http", video_codec=codec, audio_tracks=Streams({"sound": sound})
        )

    block.streams["1440p"] = video("vp09", "en")
    block.streams["1440p [de]"] = video("hevc", "de")
    block.streams["1440p [av01]"] = video("av01", "en")
    block.streams["1440p [avc1]"] = video("avc1", "en")
    assert block.stream.try_startup_alternative()
    assert block.stream.quality_playing == "1440p [avc1]"


def test_release_video_when_audio_registration_fails(mocker):
    block = _block(mocker)
    video = Stream("video", "http")
    audio = Stream("sound", "http", is_audio_only=True)
    block.driver_class = mocker.Mock()
    block.driver_class.streams_to_open.return_value = video, ("sound", audio)
    commands = block._ctx.commands
    commands.add_stream.side_effect = ["video-url", RuntimeError("audio failed")]
    with pytest.raises(RuntimeError, match="audio failed"):
        block.stream._add_to_proxy(video)
    commands.release_stream.assert_called_once_with("video-url")


def test_pressure_scans_available_heights_once_per_load(mocker):
    Settings().set("streaming/auto_pressure", True)
    block = _block(mocker, playing="1080p")
    block.is_stopped = block.sync.is_held = False
    block.is_video_initialized = True
    block.buffering.is_waiting = True
    block.video_driver.video_driver.playback_stats.return_value.dropped = None
    stream = block.stream
    stream._adapt_timer.isActive.return_value = False
    mocker.patch.object(stream, "_adapt")
    scan = mocker.spy(block.streams, "for_language")
    stream.watch_pressure()
    for _ in range(3):
        stream._sample_pressure()
    scan.assert_called_once()
    assert stream.pressure_limit == 720
    stream._adapt.assert_called_once()

    block.streams = Streams({name: block.streams[name] for name in ("360p", "1080p")})
    stream.watch_pressure()
    for _ in range(3):
        stream._sample_pressure()
    assert stream.pressure_limit == 360


def test_interactive_retry_is_one_time_and_page_scoped(mocker):
    from gridplayer.params.static import URLResolver

    block = _block(mocker)
    stream = block.stream
    page = str(block.video_params.uri)
    stream.retry_with(URLResolver.BROWSER, True)
    stream.begin_resolution(page)
    assert stream.forced == URLResolver.BROWSER
    assert stream.interactive
    stream.begin_resolution(page)
    assert not stream.interactive
    stream.retry_with(URLResolver.BROWSER, True)
    stream.begin_resolution("https://other.example/")
    assert not stream.interactive


def test_best_downgrade_keeps_resolver_ranking_at_next_height(mocker):
    block = _refused(mocker)
    block.streams["1080p [preferred]"] = Stream("better", "http", video_codec="vp09")
    block.streams["720p [other]"] = Stream("smaller", "http")
    assert block.stream.try_startup_alternative()
    assert block.stream.quality_playing == "1080p [preferred]"
    assert block.video_params.stream_quality == STREAM_QUALITY_BEST


def test_youtube_failure_log_correlates_fallback_and_audio_without_secrets(
    mocker, caplog
):
    from gridplayer.utils.video_errors import ProxyFailure

    block = _refused(mocker)
    stream = block.stream
    block.recovery.retries = 2
    stream.lookup_number = 83
    block.streams["1440p"] = Stream(
        "private", "http", format_id="271", video_codec="vp09"
    )
    block.streams["1080p"] = Stream(
        "private", "http", format_id="137", video_codec="avc1"
    )
    assert stream.try_startup_alternative()
    stream._opening_at = stream._loaded_at
    stream.note_picture()
    stream.note_picture()
    failure = ProxyFailure(
        "https://private/?token=secret", status=404, reason="private"
    )
    stream._proxied_urls = ("video", "sound")
    stream._sound_url = "sound"
    block._ctx.commands.stream_failure.side_effect = lambda url: (
        failure if url == "sound" else None
    )
    stream.note_youtube_failure()
    assert "format=271 codec=vp09" in caplog.text
    assert "format=137 codec=avc1" in caplog.text
    assert f"tile={stream.tile_number} retry=2 mode=best" in caplog.text
    assert "lookup=83 height=1080 track=audio status=404" in caplog.text
    assert caplog.text.count("first picture after fallback") == 1
    assert "private" not in caplog.text
    assert "secret" not in caplog.text
    assert stream.failed_track == "audio"
    assert stream.failed_status == 404
    stream.begin_resolution("https://example.com/watch")
    assert not stream.failed_track
    assert stream.failed_status is None


def test_youtube_failure_log_filters_untrusted_fields(mocker, caplog):
    from gridplayer.utils.list_errors import ReadErrorKind
    from gridplayer.utils.video_errors import ProxyFailure

    block = _refused(mocker, quality="1440p [secret]")
    stream = block.stream
    stream.transport = "secret"
    block.streams["1440p"] = Stream(
        "secret", "http", format_id="secret", video_codec="secret"
    )
    failure = ProxyFailure("secret", kind=ReadErrorKind.TIMEOUT, error="secret")
    block._ctx.commands.stream_failure.side_effect = lambda url: (
        failure if url == "video" else None
    )
    stream.note_youtube_failure()
    assert "kind=timeout" in caplog.text
    assert "mode=manual format=unknown codec=unknown transport=unknown" in caplog.text
    assert "secret" not in caplog.text


@pytest.mark.parametrize("quality", [STREAM_QUALITY_BEST, STREAM_QUALITY_AUTO])
def test_lower_403_tries_one_other_codec_at_that_height(mocker, quality):
    from gridplayer.utils.video_errors import ProxyFailure

    block = _refused(mocker, quality)
    stream = block.stream
    block.streams["1440p"] = Stream("high", "http", format_id="400", video_codec="av01")
    low = Stream("low", "http", format_id="399", video_codec="av01")
    alt = Stream("other", "http", format_id="137", video_codec="avc1")
    refreshed = Streams(
        {
            "1080p [avc1]": alt,
            "1080p [av01]": low,
            "1440p": block.streams["1440p"],
            "720p": Stream("small", "http"),
        }
    )
    block._ctx.commands.renewed_streams.return_value = refreshed
    block._ctx.commands.add_stream.return_value = "video"
    block._ctx.commands.stream_failure.side_effect = lambda url: (
        ProxyFailure(url, status=403) if url == "video" else None
    )
    assert stream.try_startup_alternative()
    assert stream.quality_playing == "1080p [av01]"
    assert stream.try_startup_alternative()
    stream._adapt()
    assert stream.quality_playing == "1080p [avc1]"
    assert stream.refused_height == 1440
    assert stream.refused_format == "400"
    assert not stream.try_startup_alternative()
    assert block.reset.call_count == 2
    assert block.video_params.stream_quality == quality


@pytest.mark.parametrize(
    ("retry", "hardware", "expected"),
    [
        (0, "RTX 5070 Ti", "avc1"),
        (1, "RTX 5070 Ti", "vp09"),
        (2, "RTX 5070 Ti", "avc1"),
        (1, "UHD 620", "vp09"),
    ],
)
def test_retry_rotates_distinct_encodings(mocker, retry, hardware, expected):
    mocker.patch("gridplayer.models.performance.hardware", return_value=hardware)
    block = _refused(mocker)
    block.recovery.retries = retry
    for index, codec in enumerate(("avc1", "avc1", "vp09")):
        block.streams[f"1440p [{index}]"] = Stream(
            str(index), "http", video_codec=codec
        )
    assert block.stream.try_startup_alternative()
    selected = block.streams[block.stream.quality_playing]
    assert selected.video_codec == expected
    assert selected.url == ("0", "2", "1")[retry]


@pytest.mark.parametrize(
    "case",
    [
        "ok",
        "seek",
        "late",
        "same_format",
        "other_language",
        "manual",
        "renewed",
        "wrong_video",
        "renewed_language",
        "renewed_same_id",
    ],
)
def test_early_audio_refusal_reuses_picture_once(mocker, case):
    import time

    from gridplayer.utils.video_errors import ProxyFailure
    from gridplayer.widgets.video_frame_mpv import MpvFrame

    block = _refused(
        mocker, "1440p" if case == "manual" else STREAM_QUALITY_BEST, sound=True
    )
    block.driver_class = MpvFrame
    block.is_seek_on_its_way = case == "seek"
    stream = block.stream
    stream.first_frame_ms = 5200
    stream._loaded_at = time.monotonic() - (30 if case == "late" else 5)
    tracks = Streams(
        {
            "backup": Stream(
                "other",
                "http",
                language="fr" if case == "other_language" else "en",
                format_id="141" if case == "same_format" else "140",
                is_audio_only=True,
            ),
            "initial": Stream(
                "denied", "http", language="en", format_id="141", is_audio_only=True
            ),
        }
    )
    block.streams["1440p"] = Stream("picture", "http_hls", audio_tracks=tracks)
    commands = block._ctx.commands
    if case in {"renewed", "wrong_video", "renewed_language", "renewed_same_id"}:
        fresh = Stream(
            "fresh",
            "http",
            language="de" if case == "renewed_language" else "en",
            format_id="141" if case == "renewed_same_id" else "140",
            is_audio_only=True,
        )
        commands.renewed_streams.return_value = Streams(
            {
                "1440p": Stream(
                    "new picture",
                    "http_hls",
                    format_id="400" if case == "wrong_video" else None,
                    audio_tracks=Streams({"backup": fresh}),
                )
            }
        )
    commands.add_stream.side_effect = ["video", "sound"]
    commands.stream_failure.side_effect = lambda url: (
        ProxyFailure(url, status=403) if url == "sound" else None
    )
    recovered = case in {"ok", "renewed", "wrong_video"}
    assert stream.try_startup_alternative() == recovered
    if recovered:
        assert [call.args[0].url for call in commands.add_stream.call_args_list] == [
            "picture",
            "fresh" if case == "renewed" else "other",
        ]
        assert not stream.try_startup_alternative()
        assert block.reset.call_count == 1
    else:
        block.reset.assert_not_called()
