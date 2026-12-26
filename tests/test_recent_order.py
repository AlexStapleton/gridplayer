"""A list kept in the settings comes back in the order it was saved in."""

import pytest
from PyQt6.QtCore import QSettings

from gridplayer.settings import _Settings


@pytest.mark.parametrize("count", [0, 1, 10, 11, 100])
def test_a_list_keeps_its_order(tmp_path, count):
    store = _Settings.__new__(_Settings)
    store.settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    items = [f"{n}.mp4" for n in range(count)]

    store._save_list("recent", items)

    assert store._parse_list(list, "recent") == items
