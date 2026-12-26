"""The VLC options typed in Settings: taken apart as each system writes its
paths, and told as the video's error where VLC won't start with them."""

from threading import Event
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from PyQt6.QtWidgets import QApplication

from gridplayer.vlc_player import instance as instance_module
from gridplayer.vlc_player.in_process import StartsInProcess
from gridplayer.vlc_player.instance import _iter_settings_options, typed_option_names
from gridplayer.widgets.video_frame_vlc_hw_sp import VideoDriverVLCHWSP
from gridplayer.widgets.video_frame_vlc_sw_sp import VideoDriverVLCSWSP


@pytest.fixture(scope="module", autouse=True)
def _qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def typed(monkeypatch):
    def _typed(options, is_windows):
        settings = SimpleNamespace(sync_get=lambda _key: options)
        monkeypatch.setattr(instance_module, "Settings", lambda: settings)
        monkeypatch.setattr(instance_module.env, "IS_WINDOWS", is_windows)

        return list(_iter_settings_options())

    return _typed


@pytest.mark.parametrize(
    ("options", "read"),
    [
        (r"--logfile=C:\temp\vlc.log", [r"--logfile=C:\temp\vlc.log"]),
        (r'--logfile "C:\my logs\vlc.log"', [r"--logfile=C:\my logs\vlc.log"]),
        (r'--x="C:\dir\" --y', ["--x=C:\\dir\\", "--y"]),
        ("--x='a b' --no-y", ["--x=a b", "--no-y"]),
        ("--colour=#ff0000 --y", ["--colour=#ff0000", "--y"]),
    ],
)
def test_backslashes_are_kept_on_windows(typed, options, read):
    assert typed(options, is_windows=True) == read


@pytest.mark.parametrize(
    ("options", "read"),
    [
        (r"--x=a\ b --y", ["--x=a b", "--y"]),
        ('--x="a b" --y c', ["--x=a b", "--y=c"]),
        ("--colour=#ff0000 --y", ["--colour=#ff0000", "--y"]),
        ("", []),
    ],
)
def test_elsewhere_they_are_read_as_a_shell_does(typed, options, read):
    assert typed(options, is_windows=False) == read


@pytest.mark.parametrize("is_windows", [True, False])
def test_a_quote_left_open_is_told_as_vlc_starts(typed, is_windows):
    with pytest.raises(ValueError, match="No closing quotation"):
        typed('--x="a b', is_windows)

    # asked for as the player is made, before that
    assert typed_option_names() == frozenset()


class _Player(StartsInProcess):
    def __init__(self, vlc_instance=None):
        self._log = MagicMock()
        self._instance = MagicMock(vlc_instance=vlc_instance)
        self._instance_ready_event = Event()


def test_a_vlc_that_does_not_start_is_not_waited_for():
    player = _Player()

    assert not player._is_started(MagicMock(side_effect=RuntimeError))

    assert player._instance_ready_event.is_set()
    assert player.is_start_failed
    player._instance.cleanup_instance.assert_not_called()


def test_one_that_started_before_its_player_failed_is_let_go():
    player = _Player(vlc_instance=object())

    assert not player._is_started(MagicMock(side_effect=RuntimeError))

    player._instance.cleanup_instance.assert_called_once()


def test_one_that_starts_is_waited_for_until_then():
    player = _Player()

    assert player._is_started(
        lambda: player._log.info(player._instance_ready_event.is_set())
    )

    player._log.info.assert_called_once_with(False)
    assert player._instance_ready_event.is_set()
    assert not player.is_start_failed


@pytest.mark.parametrize("driver_class", [VideoDriverVLCHWSP, VideoDriverVLCSWSP])
def test_the_video_opened_with_it_is_told(driver_class):
    class _Driver(driver_class):
        def __init__(self):
            super(driver_class, self).__init__()
            self.player = SimpleNamespace(is_start_failed=True)

        def cleanup_start(self): ...

        def cleanup_wait(self): ...

    driver = _Driver()
    loaded, errors = [], []
    driver.cmd_load_video.connect(loaded.append)
    driver.error.connect(lambda error, _lines: errors.append(error))

    driver.load_video(MagicMock())
    # not before whoever asked has heard back
    assert errors == []
    QApplication.processEvents()

    assert errors == ["VLC couldn't start. Check the VLC options in Settings."]
    assert loaded == []
