"""The user's own files written over without losing the old one on the way."""

import errno
import os
import stat
import sys
from pathlib import Path

import pytest

from gridplayer.utils import safe_write
from gridplayer.utils.safe_write import write_safely

is_posix_user = pytest.mark.skipif(
    sys.platform == "win32" or not hasattr(os, "geteuid") or os.geteuid() == 0,
    reason="needs a system and a user that file permissions hold for",
)


@pytest.fixture
def saved(tmp_path):
    path = tmp_path / "mine.gpls"
    path.write_bytes(b"old")
    return path


def _fail_part(monkeypatch, error):
    """Whatever is written beside the file fails, once some of it is there."""

    write_bytes = Path.write_bytes

    def _write_bytes(path, data):
        if path.suffix != ".part":
            return write_bytes(path, data)

        write_bytes(path, data[:1])
        raise error

    monkeypatch.setattr(Path, "write_bytes", _write_bytes)


def _names(path):
    return [each.name for each in path.parent.iterdir()]


def test_written_over_with_nothing_left_beside_it(saved):
    write_safely(saved, b"new")

    assert saved.read_bytes() == b"new"
    assert _names(saved) == ["mine.gpls"]


def test_a_new_file_is_made(tmp_path):
    write_safely(tmp_path / "new.gpls", b"new")

    assert (tmp_path / "new.gpls").read_bytes() == b"new"


def test_a_full_disk_leaves_the_old_one(saved, monkeypatch):
    _fail_part(monkeypatch, OSError(errno.ENOSPC, "No space left on device"))

    with pytest.raises(OSError, match="No space left"):
        write_safely(saved, b"new")

    assert saved.read_bytes() == b"old"
    assert _names(saved) == ["mine.gpls"]


def test_where_only_the_file_can_be_written_it_is_written_over(saved, monkeypatch):
    _fail_part(monkeypatch, PermissionError(errno.EACCES, "Permission denied"))

    write_safely(saved, b"new")

    assert saved.read_bytes() == b"new"
    assert _names(saved) == ["mine.gpls"]


def test_one_another_program_has_open_is_written_over(saved, monkeypatch):
    """Windows refuses to put a file in the place of an open one."""

    def _replace(self, target):
        raise PermissionError(errno.EACCES, "The process cannot access the file")

    monkeypatch.setattr(safe_write.Path, "replace", _replace)

    write_safely(saved, b"new")

    assert saved.read_bytes() == b"new"
    assert _names(saved) == ["mine.gpls"]


@pytest.mark.skipif(sys.platform == "win32", reason="links need a privilege there")
def test_a_link_stays_one(saved, tmp_path):
    link = tmp_path / "link.gpls"
    link.symlink_to(saved)

    write_safely(link, b"new")

    assert link.is_symlink()
    assert saved.read_bytes() == b"new"


@pytest.mark.skipif(sys.platform == "win32", reason="permissions as on Unix")
def test_who_may_read_it_stays(saved):
    saved.chmod(0o600)

    write_safely(saved, b"new")

    assert stat.S_IMODE(saved.stat().st_mode) == 0o600


@is_posix_user
def test_a_read_only_one_is_refused(saved):
    saved.chmod(0o400)

    with pytest.raises(PermissionError):
        write_safely(saved, b"new")

    assert saved.read_bytes() == b"old"
