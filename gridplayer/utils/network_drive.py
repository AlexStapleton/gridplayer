"""Files on a network drive that may be gone: Windows takes half a minute to say
so, which on the interface's thread is a player that doesn't answer."""

import ctypes
from collections.abc import Callable
from pathlib import Path

from PyQt6.QtCore import QObject

from gridplayer.params import env
from gridplayer.utils.off_thread import OffThread

_DRIVE_REMOTE = 4


def is_on_network(path: Path) -> bool:
    """By its place alone, the drive not asked. Only told on Windows."""

    if not env.IS_WINDOWS:
        return False

    if str(path).startswith("\\\\"):
        return True

    return ctypes.windll.kernel32.GetDriveTypeW(f"{path.drive}\\") == _DRIVE_REMOTE


def is_file_gone(uri: Path | str) -> bool:
    """Whether it is a file, not a link, and isn't there."""

    if not isinstance(uri, Path):
        return False

    try:
        return not uri.exists()
    except OSError:
        return True


class FileLook(QObject):
    """Looks for a file and goes on with whether it is there: at once, or for one
    on the network once it is known, unless another was looked for since."""

    def __init__(self, parent=None):
        super().__init__(parent)

        self._then: Callable[[bool], None] | None = None
        self._asked = 0

        self._off_thread = OffThread(self)
        self._off_thread.done.connect(self._on_done)

    def look(
        self, path: Path, exists: Callable[[Path], bool], then: Callable[[bool], None]
    ) -> None:
        self._asked += 1

        if not is_on_network(path):
            then(exists(path))
            return

        self._then = then
        self._off_thread.run(str(self._asked), exists, path)

    def _on_done(self, asked: str, is_there, error):
        if asked == str(self._asked):
            self._then(bool(is_there) and error is None)
