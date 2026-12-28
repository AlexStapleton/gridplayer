"""The app lets go of the folder it is started in, on Windows, with what it was
given relative to it made whole first."""

import os
import sys
from pathlib import Path

import pytest

from gridplayer.main import working_folder
from gridplayer.main.working_folder import leave_working_folder


@pytest.fixture(autouse=True)
def started_in(tmp_path, monkeypatch):
    videos, home = tmp_path / "videos", tmp_path / "home"
    videos.mkdir()
    home.mkdir()

    monkeypatch.chdir(videos)
    monkeypatch.setattr(working_folder.Path, "home", lambda: home)
    for name in working_folder._PATHS_GIVEN:
        monkeypatch.delenv(name, raising=False)

    return videos, home


def test_files_are_the_same_ones_from_anywhere(monkeypatch, started_in):
    videos, _home = started_in
    monkeypatch.setattr(
        sys, "argv", ["gridplayer", "a.mp4", str(videos / "b.mp4"), "http://tv/1"]
    )

    leave_working_folder()

    assert sys.argv[1:] == [
        str(videos / "a.mp4"),
        str(videos / "b.mp4"),
        "http://tv/1",
    ]


@pytest.mark.parametrize("is_windows", [True, False])
def test_only_windows_keeps_the_folder_from_others(monkeypatch, started_in, is_windows):
    videos, home = started_in
    monkeypatch.setattr(working_folder.env, "IS_WINDOWS", is_windows)
    monkeypatch.setattr(sys, "argv", ["gridplayer"])
    monkeypatch.setenv("GP_USER_DATA_DIR", "data")
    monkeypatch.setenv("GP_CHROMIUM_PATH", "browser/chrome.exe")

    leave_working_folder()

    assert Path.cwd().samefile(home if is_windows else videos)
    # given relative to where the app was started
    assert Path(os.environ["GP_USER_DATA_DIR"]) == videos / "data"
    assert Path(os.environ["GP_CHROMIUM_PATH"]) == videos / "browser/chrome.exe"


def test_with_no_home_it_stays(monkeypatch, started_in, tmp_path):
    videos, _home = started_in
    monkeypatch.setattr(working_folder.env, "IS_WINDOWS", True)
    monkeypatch.setattr(working_folder.Path, "home", lambda: tmp_path / "gone")
    monkeypatch.setattr(sys, "argv", ["gridplayer"])

    leave_working_folder()

    assert Path.cwd().samefile(videos)
