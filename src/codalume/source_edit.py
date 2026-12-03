"""Preview and safely replace individual source files."""

import os
import secrets
import stat
from collections.abc import Iterator
from dataclasses import dataclass
from difflib import diff_bytes, unified_diff
from pathlib import Path

from codalume.source_io import (
    MAX_SOURCE_BYTES,
    SourceError,
    SourceSnapshot,
    fingerprint,
    parent_directory,
    read_snapshot_at,
)

_MAX_CHANGE_BYTES = 128 * 1024 * 1024


@dataclass(frozen=True)
class SourceChange:
    file: Path
    before: SourceSnapshot
    after: bytes


class EditProposals:
    def __init__(self) -> None:
        self.changes: list[SourceChange] = []
        self._proposed_bytes = 0

    def add(self, file: Path, before: SourceSnapshot, after: bytes) -> None:
        self.changes.append(self.propose(file, before, after))

    def propose(self, file: Path, before: SourceSnapshot, after: bytes) -> SourceChange:
        """Charge the proposal budget and return a change for immediate use."""
        if len(after) > MAX_SOURCE_BYTES:
            limit = MAX_SOURCE_BYTES // (1024 * 1024)
            raise SourceError(f"Proposed output for {file.as_posix()!r} exceeds {limit} MiB.")
        proposed_bytes = self._proposed_bytes + len(before.content) + len(after)
        if proposed_bytes > _MAX_CHANGE_BYTES:
            limit = _MAX_CHANGE_BYTES // (1024 * 1024)
            raise SourceError(
                f"Edit proposals exceed {limit} MiB at {file.as_posix()!r}. "
                "Select a smaller directory."
            )
        self._proposed_bytes = proposed_bytes
        return SourceChange(file, before, after)


def _diff_path(prefix: bytes, file: Path) -> bytes:
    path = prefix + os.fsencode(file.as_posix())
    if all(32 <= byte < 127 and byte not in (34, 92) for byte in path):
        return path
    escaped = bytearray(b'"')
    for byte in path:
        if byte in (34, 92):
            escaped.extend((92, byte))
        elif 32 <= byte < 127:
            escaped.append(byte)
        else:
            escaped.extend(f"\\{byte:03o}".encode("ascii"))
    return bytes(escaped) + b'"'


def unified_patch(change: SourceChange) -> Iterator[bytes]:
    lines = diff_bytes(
        unified_diff,
        change.before.content.splitlines(keepends=True),
        change.after.splitlines(keepends=True),
        fromfile=_diff_path(b"a/", change.file),
        tofile=_diff_path(b"b/", change.file),
    )
    for line in lines:
        yield line
        if not line.endswith(b"\n"):
            yield b"\n\\ No newline at end of file\n"


def supports_write() -> bool:
    return os.open in os.supports_dir_fd and hasattr(os, "O_NOFOLLOW")


def _verify_source(directory: int, change: SourceChange) -> os.stat_result:
    info = os.stat(change.file.name, dir_fd=directory, follow_symlinks=False)
    if fingerprint(info) != fingerprint(change.before.info):
        raise SourceError("Source changed after it was read.")
    if info.st_nlink != 1:
        raise SourceError("Refusing to replace a file with multiple hard links.")
    if info.st_uid != os.geteuid() or not info.st_mode & stat.S_IWUSR:
        raise SourceError("The source must belong to the current user and be writable.")
    if info.st_mode & (stat.S_ISUID | stat.S_ISGID | stat.S_ISVTX):
        raise SourceError("Refusing to replace a file with special permission bits.")
    current = read_snapshot_at(directory, change.file.name)
    if fingerprint(current.info) != fingerprint(info) or current.content != change.before.content:
        raise SourceError("Source changed after it was read.")
    return info


def _replace(root: Path, change: SourceChange) -> None:
    with parent_directory(root, change.file) as directory:
        info = _verify_source(directory, change)
        name = f".codalume-{secrets.token_hex(12)}.tmp"
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        fd = os.open(name, flags, mode=0o600, dir_fd=directory)
        installed = False
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(change.after)
                stream.flush()
                if os.fstat(stream.fileno()).st_gid != info.st_gid:
                    os.fchown(stream.fileno(), -1, info.st_gid)
                os.fchmod(stream.fileno(), stat.S_IMODE(info.st_mode))
                os.fsync(stream.fileno())
                written = os.fstat(stream.fileno())

            with parent_directory(root, change.file) as current:
                if not os.path.samestat(os.fstat(directory), os.fstat(current)):
                    raise SourceError("Source parent changed after it was opened.")
                _verify_source(current, change)
                pending = os.stat(name, dir_fd=directory, follow_symlinks=False)
                if fingerprint(written) != fingerprint(pending):
                    raise SourceError("The temporary file changed before replacement.")
                os.replace(name, change.file.name, src_dir_fd=directory, dst_dir_fd=current)
                installed = True
        finally:
            if not installed:
                try:
                    os.unlink(name, dir_fd=directory)
                except FileNotFoundError:
                    pass


def apply_changes(
    root: Path, changes: list[SourceChange], *, describe_cancellation: bool = False
) -> None:
    if not supports_write():
        raise SourceError("Writing changes requires a platform with directory-descriptor support.")
    applied = 0
    active = None
    try:
        for active in changes:
            with parent_directory(root, active.file) as directory:
                _verify_source(directory, active)
        for active in changes:
            _replace(root, active)
            applied += 1
    except KeyboardInterrupt as exc:
        if not describe_cancellation:
            raise
        unit = "update" if applied == 1 else "updates"
        raise SourceError(
            f"Cancelled after confirming {applied} {unit}. "
            "Preview the current files before retrying."
        ) from exc
    except (OSError, SourceError) as exc:
        assert active is not None
        unit = "file" if applied == 1 else "files"
        raise SourceError(
            f"Could not update {active.file.as_posix()!r} after updating {applied} {unit}: {exc}"
        ) from exc
