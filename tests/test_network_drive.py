"""A file on a network drive is looked for off the interface's thread."""

import ctypes
import threading
import time
from pathlib import Path, PureWindowsPath
from types import SimpleNamespace

import pytest
from PyQt6.QtTest import QTest

from gridplayer.utils import network_drive
from gridplayer.utils.network_drive import FileLook, is_on_network


@pytest.mark.parametrize(
    ("path", "is_network"),
    [
        (r"\\nas\films\a.mkv", True),
        (r"Z:\films\a.mkv", True),
        (r"C:\films\a.mkv", False),
    ],
)
def test_told_by_its_place(monkeypatch, path, is_network):
    drives = {"Z:\\": 4, "C:\\": 3}
    kernel32 = SimpleNamespace(GetDriveTypeW=drives.__getitem__)
    monkeypatch.setattr(
        ctypes, "windll", SimpleNamespace(kernel32=kernel32), raising=False
    )
    monkeypatch.setattr(network_drive.env, "IS_WINDOWS", True)

    assert is_on_network(PureWindowsPath(path)) is is_network


def test_never_elsewhere(monkeypatch):
    monkeypatch.setattr(network_drive.env, "IS_WINDOWS", False)

    assert not is_on_network(Path("//nas/films/a.mkv"))


def test_one_of_this_computers_is_known_at_once(tmp_path):
    told = []

    FileLook().look(tmp_path, Path.exists, told.append)

    assert told == [True]


def test_one_on_the_network_does_not_hold_the_app_up(monkeypatch):
    monkeypatch.setattr(network_drive, "is_on_network", lambda _path: True)
    answer = threading.Event()
    on = []

    def _slow(_path):
        on.append(threading.current_thread())
        answer.wait(5)
        return True

    told = []
    look = FileLook()
    look.look(Path("a"), _slow, lambda is_there: told.append(("a", is_there)))
    # the last one asked for is the one wanted
    look.look(Path("b"), _slow, lambda is_there: told.append(("b", is_there)))
    assert told == []

    answer.set()
    end = time.monotonic() + 5
    while len(told) < 1 and time.monotonic() < end:
        QTest.qWait(10)
    QTest.qWait(50)

    assert told == [("b", True)]
    assert threading.main_thread() not in on


def test_one_that_cannot_be_looked_for_is_not_there(monkeypatch):
    monkeypatch.setattr(network_drive, "is_on_network", lambda _path: True)

    def _fails(_path):
        raise OSError("The network path was not found")

    told = []
    look = FileLook()
    look.look(Path("a"), _fails, told.append)

    end = time.monotonic() + 5
    while not told and time.monotonic() < end:
        QTest.qWait(10)

    assert told == [False]
