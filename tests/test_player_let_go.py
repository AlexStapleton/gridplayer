"""A player let go of leaves nothing behind in the process it ran in."""

import threading
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from gridplayer.multiprocess.instance_process import InstanceProcess
from gridplayer.vlc_player.player_base_threaded import VlcPlayerThreaded
from gridplayer.widgets import video_frame_vlc_hw
from gridplayer.widgets.video_frame_vlc_hw import PlayerProcessSingleVLCHW


class _Player(VlcPlayerThreaded):
    """One with no VLC, its commands and its pipe as they are."""

    def __init__(self, release_callback):
        from gridplayer.multiprocess.command_loop import CommandLoopThreaded

        CommandLoopThreaded.__init__(self, vlc_instance=MagicMock())
        self._is_released = False
        self._release_callback = release_callback

    def init_player(self): ...

    def cleanup(self):
        self._is_released = True
        self._release_callback()

    def cleanup_final(self):
        self.cmd_loop_terminate()


# all of VlcPlayerBase's that a player has to have, none of it asked for here
_Player.__abstractmethods__ = frozenset()


def test_its_process_forgets_it_and_its_pipe_is_closed():
    process = MagicMock(player_count=MagicMock(value=2))
    player = _Player(lambda: InstanceProcess.release_player(process, "one"))
    process._players = {"one": player, "two": object()}

    player.start()
    player.cmd_send_self("cleanup")
    player._thread.join(10)

    assert not player._thread.is_alive()
    assert list(process._players) == ["two"]
    assert player._pipe.closed
    assert player._self_pipe.closed
    # another still plays
    process.cleanup.assert_not_called()


@pytest.fixture
def hw_player(monkeypatch):
    """One of VLC Hardware's on Linux, which loads alone."""

    monkeypatch.setattr(video_frame_vlc_hw.env, "IS_LINUX", True)
    for name in ("init_player", "notify_load_video_done", "cleanup"):
        monkeypatch.setattr(VlcPlayerThreaded, name, lambda *_a: None, raising=False)

    def _make(semaphore):
        player = object.__new__(PlayerProcessSingleVLCHW)
        player.__dict__.update(
            id="one",
            win_id=1,
            init_semaphore=semaphore,
            _is_loading_alone=False,
            _loading_lock=threading.Lock(),
            _log=MagicMock(),
            _media_player=MagicMock(),
            cmd_send=MagicMock(),
            release_callback=MagicMock(),
        )
        return player

    return _make


def _free(semaphore) -> int:
    count = 0
    while semaphore.acquire(blocking=False):
        count += 1
    for _ in range(count):
        semaphore.release()
    return count


@pytest.mark.parametrize("loads", [0, 1, 3])
def test_loading_one_at_a_time_outlasts_a_player(hw_player, loads):
    semaphore = threading.Semaphore()
    player = hw_player(semaphore)

    player.init_player()
    assert _free(semaphore) == 0

    for _ in range(loads):
        player.notify_load_video_done(SimpleNamespace())
    player.cleanup()

    assert _free(semaphore) == 1
