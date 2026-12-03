"""Verify, lock and atomically activate an immutable managed tool generation."""

import errno
import hashlib
import os
import re
import secrets
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from time import monotonic, sleep
from typing import BinaryIO

from codalume.discovery import is_link
from codalume.managed_artifacts import _MAX_EXPANDED_BYTES, stage_managed_artifact
from codalume.managed_cache import ManagedCache, ManagedCacheError, _check_directories
from codalume.managed_manifest import ApprovedArtifact, load_managed_manifest

_GENERATION = re.compile(rb"gen-[0-9a-f]{32}")
_LOCK_WAIT = 10.0


class InstalledArtifactError(ManagedCacheError):
    """An existing cache entry is incomplete or corrupt."""


def _windows_permissions(path: Path) -> None:
    if os.name != "nt":
        return
    from codalume.windows_cache_security import verify_windows_cache_directory

    home = Path.home().resolve()
    if not path.is_relative_to(home):
        raise ManagedCacheError("Choose a Windows managed cache below your user profile.")
    for component in (*reversed(path.parents), path):
        if component.is_relative_to(home) and component.exists():
            verify_windows_cache_directory(component)


def _create_entry_paths(cache: ManagedCache, entry: Path) -> None:
    _windows_permissions(cache.directory.parent)
    cache.directory.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    for directory in (*reversed(entry.parents), entry):
        if directory.is_relative_to(cache.directory):
            directory.mkdir(mode=0o700, exist_ok=True)
            _check_directories(directory, private_from=cache.directory)
            _windows_permissions(directory)


def _require_regular(info: os.stat_result) -> None:
    if is_link(info) or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise InstalledArtifactError("The managed cache contains a link or a non-regular entry.")
    if os.name != "nt" and (info.st_uid != os.geteuid() or info.st_mode & 0o077):
        raise InstalledArtifactError("The managed cache file is not private to this user.")


@contextmanager
def _open_regular(
    path: Path, *, lock_file: bool = False, create_lock: bool = True
) -> Iterator[BinaryIO]:
    base_flags = getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        _require_regular(path.lstat())
    except FileNotFoundError:
        if not lock_file or not create_lock:
            raise
    flags = os.O_RDWR if lock_file else os.O_RDONLY
    if lock_file and create_lock:
        flags |= os.O_CREAT
    fd = os.open(path, base_flags | flags | getattr(os, "O_BINARY", 0), 0o600)
    try:
        info = os.fstat(fd)
        _require_regular(info)
        if not os.path.samestat(info, path.lstat()):
            raise InstalledArtifactError("The managed cache changed while being opened.")
        _windows_permissions(path)
        with os.fdopen(fd, "r+b" if lock_file else "rb", closefd=False) as stream:
            yield stream
    finally:
        os.close(fd)


def _lock_attempt(fd: int) -> None:
    if os.name == "nt":
        import msvcrt

        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    else:
        import fcntl

        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


@contextmanager
def _entry_lock(path: Path, timeout: float = _LOCK_WAIT, *, create: bool = True) -> Iterator[None]:
    deadline = monotonic() + timeout
    with _open_regular(path, lock_file=True, create_lock=create) as handle:
        while True:
            try:
                _lock_attempt(handle.fileno())
                break
            except OSError as error:
                if error.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                    raise
                remaining = deadline - monotonic()
                if remaining <= 0:
                    raise ManagedCacheError(
                        "Another process is setting up this tool. Retry shortly."
                    ) from None
                sleep(min(0.05, remaining))
        # Closing the persistent lock file releases the OS lock, including on process exit.
        yield


def _verify_binary(path: Path, artifact: ApprovedArtifact) -> None:
    digest = hashlib.sha256()
    count = 0
    with _open_regular(path) as source:
        info = os.fstat(source.fileno())
        if os.name != "nt" and not info.st_mode & stat.S_IXUSR:
            raise InstalledArtifactError("The managed executable lacks user execute permission.")
        while chunk := source.read(64 * 1024):
            count += len(chunk)
            if count > _MAX_EXPANDED_BYTES:
                raise InstalledArtifactError("The installed managed tool exceeds its size limit.")
            digest.update(chunk)
        if info.st_size != count or digest.hexdigest() != artifact.binary_sha256:
            raise InstalledArtifactError(
                "The managed executable no longer matches its pinned SHA-256."
            )


def _active_binary(
    cache: ManagedCache, entry: Path, executable: str, artifact: ApprovedArtifact
) -> Path | None:
    try:
        with _open_regular(entry / "active") as pointer:
            name = pointer.read(37)
    except FileNotFoundError:
        return None
    if _GENERATION.fullmatch(name) is None:
        raise InstalledArtifactError("The managed cache activation marker is invalid.")
    directory = entry / name.decode("ascii")
    _check_directories(directory, private_from=cache.directory)
    binary = directory / executable
    try:
        _verify_binary(binary, artifact)
    except FileNotFoundError:
        raise InstalledArtifactError("The active managed executable is missing.") from None
    return binary


def _remove_pending(entry: Path, executable: str) -> None:
    directory = entry / ".pending"
    _check_directories(directory, private_from=entry)
    _windows_permissions(directory)
    if not directory.exists():
        return
    if any(file.name != executable for file in directory.iterdir()):
        raise ManagedCacheError("The pending cache directory contains unrelated files.")
    binary = directory / executable
    try:
        _require_regular(binary.lstat())
        _windows_permissions(binary)
        binary.unlink()
    except FileNotFoundError:
        pass
    directory.rmdir()


def _remove_pending_pointer(entry: Path) -> None:
    pointer_tmp = entry / ".active.pending"
    try:
        _require_regular(pointer_tmp.lstat())
        _windows_permissions(pointer_tmp)
        pointer_tmp.unlink()
    except FileNotFoundError:
        pass


def _publish(
    cache: ManagedCache, entry: Path, tool: str, executable: str, artifact: ApprovedArtifact
) -> Path:
    _remove_pending(entry, executable)
    _remove_pending_pointer(entry)
    pointer_tmp = entry / ".active.pending"
    pending = entry / ".pending"
    pending.mkdir(mode=0o700)
    _windows_permissions(pending)
    binary = pending / executable
    with stage_managed_artifact(tool, cache.target, consent=True) as staged:
        flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0)
        with (
            staged.open("rb") as source,
            os.fdopen(os.open(binary, flags, 0o700), "wb") as destination,
        ):
            count = 0
            while chunk := source.read(64 * 1024):
                count += len(chunk)
                if count > _MAX_EXPANDED_BYTES:
                    raise InstalledArtifactError("The staged executable exceeds its size limit.")
                destination.write(chunk)
            destination.flush()
            os.fsync(destination.fileno())
        _verify_binary(binary, artifact)
    name = f"gen-{secrets.token_hex(16)}"
    generation = entry / name
    os.rename(pending, generation)
    fd = os.open(
        pointer_tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0), 0o600
    )
    with os.fdopen(fd, "wb") as temporary:
        temporary.write(name.encode("ascii"))
        temporary.flush()
        os.fsync(temporary.fileno())
    _windows_permissions(pointer_tmp)
    os.replace(pointer_tmp, entry / "active")
    return generation / executable


def _tool_info(cache: ManagedCache, tool: str) -> tuple[Path, str, ApprovedArtifact]:
    record = load_managed_manifest().get(tool)
    if record is None:
        raise ManagedCacheError("This tool has no managed artifact.")
    artifact = record.artifacts.get(cache.target)
    if artifact is None:
        raise ManagedCacheError(record.deferred_reason or "This target has no managed artifact.")
    suffix = ".exe" if cache.target.startswith("windows-") else ""
    return cache.entry(tool, record.version), f"{tool}{suffix}", artifact


def installed_managed_tool(cache: ManagedCache, tool: str) -> Path | None:
    """Find a verified active executable without changing the cache."""
    entry, executable, artifact = _tool_info(cache, tool)
    return _active_binary(cache, entry, executable, artifact)


def install_managed_tool(
    cache: ManagedCache, tool: str, *, consent: bool = False, offline: bool = False
) -> Path:
    """Return the verified installation, or install it under an exclusive artifact lock."""
    entry, executable, artifact = _tool_info(cache, tool)
    try:
        active = _active_binary(cache, entry, executable, artifact)
    except InstalledArtifactError:
        if not consent or offline:
            raise
        active = None
    if active is not None:
        return active
    if offline or not consent:
        raise ManagedCacheError("Use a local tool or approve setup while online.")
    try:
        _create_entry_paths(cache, entry)
        with _entry_lock(entry / ".lock"):
            try:
                active = _active_binary(cache, entry, executable, artifact)
            except InstalledArtifactError:
                active = None
            return (
                active if active is not None else _publish(cache, entry, tool, executable, artifact)
            )
    except OSError as error:
        raise ManagedCacheError("Cannot update the private managed tool cache.") from error
