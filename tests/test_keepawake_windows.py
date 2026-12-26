"""The screen saver on Windows, turned off for the whole session while a video
plays: back on once none does, and as the app goes."""

import ctypes
import importlib.util
from types import SimpleNamespace

import pytest

from gridplayer.params import env
from gridplayer.utils import keepawake

SPI_SETSCREENSAVEACTIVE = 0x0011


@pytest.fixture
def screensaver():
    """Whether it was last turned on or off."""

    return []


@pytest.fixture
def windows(monkeypatch, screensaver):
    """The module as Windows has it."""

    def _set(action, value, _param, _flags):
        assert action == SPI_SETSCREENSAVEACTIVE
        screensaver.append(bool(value))
        return 1

    windll = SimpleNamespace(
        kernel32=SimpleNamespace(SetThreadExecutionState=lambda _flags: 1),
        user32=SimpleNamespace(SystemParametersInfoW=_set),
    )
    monkeypatch.setattr(ctypes, "windll", windll, raising=False)
    monkeypatch.setattr(env, "IS_WINDOWS", True)

    spec = importlib.util.spec_from_file_location("keepawake_win", keepawake.__file__)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    return module


def test_off_while_playing_and_back_after(windows, screensaver):
    keep_awake = windows.KeepAwake()

    keep_awake.set_mode(windows.KeepAwakeMode.SCREEN)
    keep_awake.set_mode(windows.KeepAwakeMode.NONE)

    assert screensaver == [False, True]


def test_back_as_the_app_goes_in_the_middle_of_it(windows, screensaver):
    windows.KeepAwake().set_mode(windows.KeepAwakeMode.SCREEN)

    windows.let_screensaver_back()

    assert screensaver == [False, True]


def test_left_alone_where_it_was_not_turned_off(windows, screensaver):
    keep_awake = windows.KeepAwake()
    keep_awake.set_mode(windows.KeepAwakeMode.SLEEP)

    windows.let_screensaver_back()

    assert screensaver == []


def test_elsewhere_there_is_nothing_to_put_back(monkeypatch):
    monkeypatch.setattr(env, "IS_WINDOWS", False)

    keepawake.let_screensaver_back()
