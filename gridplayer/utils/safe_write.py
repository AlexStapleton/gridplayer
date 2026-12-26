"""A file of the user's written over without the old one lost on the way."""

import contextlib
import errno
import os
import shutil
import time
from pathlib import Path

from gridplayer.params import env

# no file of our own can be put beside it, or put in its place: a folder that
# isn't ours to write to, a file mounted on its own, a name already as long as
# it can be, or on Windows a file another program has open
_ONLY_IN_PLACE = frozenset(
    {errno.EACCES, errno.EPERM, errno.EROFS, errno.EBUSY, errno.ENAMETOOLONG}
)

# half a second, for whoever has it open to be done with it
_REPLACE_TRIES = 10
_REPLACE_WAIT_S = 0.05


def write_safely(path: Path, data: bytes) -> None:
    """Written beside it first, then put in its place: a full disk or a crash
    leaves the old file as it was.

    Where only the file itself can be written to, it is written over. A file
    that is read-only is refused, as it would be written to directly.
    """

    # the file a link leads to is the one replaced, not the link
    path = Path(os.path.realpath(path))

    if path.exists():
        with path.open("r+b"):
            pass

    part = path.with_name(f"{path.name}.{os.getpid()}.part")

    try:
        _replace(path, part, data)
    except OSError as e:
        with contextlib.suppress(OSError):
            part.unlink()

        if e.errno not in _ONLY_IN_PLACE:
            raise

        path.write_bytes(data)


def _replace(path: Path, part: Path, data: bytes) -> None:
    with part.open("wb") as file:
        file.write(data)
        file.flush()

        # on the disk before the old one goes, should the power go
        os.fsync(file.fileno())

    # who may read it stays as it was
    with contextlib.suppress(OSError):
        shutil.copymode(path, part)

    _put_in_place(part, path)


def _put_in_place(part: Path, path: Path) -> None:
    """Windows refuses it while anything has the file open, which a virus
    scanner or OneDrive does for a moment: tried again for a while."""

    tries = _REPLACE_TRIES if env.IS_WINDOWS else 1

    for _ in range(tries - 1):
        try:
            part.replace(path)
        except PermissionError:
            time.sleep(_REPLACE_WAIT_S)
        else:
            return

    part.replace(path)
