"""Software VLC's frames copied only for a cell that is seen."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from PyQt6.QtWidgets import QApplication

from gridplayer.widgets.shared_frame import ShowsSharedFrames


@pytest.fixture(scope="module", autouse=True)
def _qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def driver():
    driver = ShowsSharedFrames()
    driver.__dict__.update(
        _shared_memory=object(),
        _width=4,
        _height=2,
        _frame_reader=SimpleNamespace(read=MagicMock(return_value=b"frame")),
        _image_dest=MagicMock(),
        _log=MagicMock(),
    )
    return driver


def _shown(driver):
    return driver._image_dest.present_rgb32.call_count


def test_many_before_the_window_shows_one_are_copied_once(driver):
    for _ in range(5):
        driver._schedule_show()
    QApplication.processEvents()

    assert _shown(driver) == 1


def test_none_while_it_is_hidden_and_the_last_as_it_is_seen(driver):
    driver.set_on_show(False)
    for _ in range(5):
        driver._schedule_show()
    QApplication.processEvents()
    assert _shown(driver) == 0

    # at once: its cell is about to be painted
    driver.set_on_show(True)
    assert _shown(driver) == 1

    driver.set_on_show(True)
    assert _shown(driver) == 1


def test_a_hidden_one_asked_for_its_picture_takes_it(driver):
    driver.set_on_show(False)
    driver._schedule_show()

    driver.take_waiting_frame()

    assert _shown(driver) == 1
