"""A playlist with a file whose name isn't UTF-8, as Linux lets it be."""

import os
import sys

import pytest

from gridplayer.models.playlist import Playlist
from gridplayer.models.video import Video

pytestmark = pytest.mark.skipif(
    sys.platform != "linux", reason="only Linux has names that aren't UTF-8"
)


def test_saved_and_opened_again(tmp_path):
    video = tmp_path / os.fsdecode(b"caf\xe9.mp4")
    video.touch()
    path = tmp_path / "mine.gpls"

    Playlist(videos=[Video(uri=video)]).save(path)

    path.read_text(encoding="utf-8")
    assert [v.uri for v in Playlist.read(path).videos] == [video]
