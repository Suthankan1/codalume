"""Read discovered files without following replacement links."""

import os
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from codalume.discovery import is_link

MAX_SOURCE_BYTES = 8 * 1024 * 1024


class SourceError(Exception):
    """A source file could not be read safely."""


@dataclass(frozen=True)
class SourceSnapshot:
    content: bytes
    info: os.stat_result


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


def _read(fd: int, max_bytes: int, expected: os.stat_result | None = None) -> SourceSnapshot:
    with os.fdopen(fd, "rb") as stream:
        before = os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode):
            raise SourceError("Expected a regular source file.")
        if expected is not None and fingerprint(expected) != fingerprint(before):
            raise SourceError("Source changed before it could be read.")
        if before.st_size > max_bytes:
            limit = (
                f"{MAX_SOURCE_BYTES // (1024 * 1024)} MiB"
                if max_bytes == MAX_SOURCE_BYTES
                else f"{max_bytes} byte"
            )
            raise SourceError(f"File exceeds the {limit} limit.")
        content = stream.read(before.st_size + 1)
        if len(content) != before.st_size or fingerprint(before) != fingerprint(
            os.fstat(stream.fileno())
        ):
            raise SourceError("Source changed while it was being read.")
    return SourceSnapshot(content, before)


def read_snapshot_at(
    directory: int, name: str, *, max_bytes: int = MAX_SOURCE_BYTES
) -> SourceSnapshot:
    flags = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW
    return _read(os.open(name, flags, dir_fd=directory), max_bytes)


def read_snapshot(
    root: Path, relative: Path, *, max_bytes: int = MAX_SOURCE_BYTES
) -> SourceSnapshot:
    _validate(root, relative)
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    try:
        if os.open in os.supports_dir_fd and hasattr(os, "O_NOFOLLOW"):
            with parent_directory(root, relative) as directory:
                return read_snapshot_at(directory, relative.name, max_bytes=max_bytes)

        path = root / relative
        before = _plain_file(path)
        snapshot = _read(os.open(path, flags), max_bytes, expected=before)
        if fingerprint(before) != fingerprint(_plain_file(path)):
            raise SourceError("Source changed while it was being read.")
        return snapshot
    except (OSError, SourceError) as exc:
        raise SourceError(f"Could not read {relative.as_posix()!r}: {exc}") from exc


def read_source(root: Path, relative: Path, *, max_bytes: int = MAX_SOURCE_BYTES) -> bytes:
    return read_snapshot(root, relative, max_bytes=max_bytes).content
