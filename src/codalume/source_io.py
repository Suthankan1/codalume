"""Read discovered files without following replacement links."""

import os
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from codalume.discovery import is_link


class SourceError(Exception):
    """A source file could not be read safely."""


def fingerprint(info: os.stat_result) -> tuple[int, int, int, int, int, int]:
    return info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _validate(root: Path, relative: Path) -> None:
    if not root.is_absolute() or relative.anchor or not relative.parts or ".." in relative.parts:
        raise SourceError(f"Invalid source path {relative.as_posix()!r}.")


@contextmanager
def parent_directory(root: Path, relative: Path) -> Iterator[int]:
    """Open the parent by directory descriptor on platforms supporting openat."""
    _validate(root, relative)
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    directory = os.open(root.anchor, flags)
    try:
        for part in (*root.parts[1:], *relative.parts[:-1]):
            child = os.open(part, flags, dir_fd=directory)
            os.close(directory)
            directory = child
        yield directory
    finally:
        os.close(directory)


def _plain_file(path: Path) -> os.stat_result:
    for directory in reversed(path.parents):
        info = directory.lstat()
        if is_link(info) or not stat.S_ISDIR(info.st_mode):
            raise SourceError(f"Source parent changed: {str(directory)!r}.")
    info = path.lstat()
    if is_link(info) or not stat.S_ISREG(info.st_mode):
        raise SourceError(f"Expected a regular file at {str(path)!r}.")
    return info


def _read(fd: int, expected: os.stat_result | None = None) -> bytes:
    with os.fdopen(fd, "rb") as stream:
        before = os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode):
            raise SourceError("Expected a regular source file.")
        if expected is not None and fingerprint(expected) != fingerprint(before):
            raise SourceError("Source changed before it could be read.")
        content = stream.read()
        if fingerprint(before) != fingerprint(os.fstat(stream.fileno())):
            raise SourceError("Source changed while it was being read.")
    return content


def read_source(root: Path, relative: Path) -> bytes:
    _validate(root, relative)
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    try:
        if os.open in os.supports_dir_fd and hasattr(os, "O_NOFOLLOW"):
            with parent_directory(root, relative) as directory:
                return _read(os.open(relative.name, flags | os.O_NOFOLLOW, dir_fd=directory))

        path = root / relative
        before = _plain_file(path)
        content = _read(os.open(path, flags), expected=before)
        if fingerprint(before) != fingerprint(_plain_file(path)):
            raise SourceError("Source changed while it was being read.")
        return content
    except (OSError, SourceError) as exc:
        raise SourceError(f"Could not read {relative.as_posix()!r}: {exc}") from exc
