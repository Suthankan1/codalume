"""Inspect installed tool versions and clean only unpublished cache staging."""

import os
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from codalume.managed_cache import ManagedCache, ManagedCacheError, _check_directories
from codalume.managed_install import (
    _GENERATION,
    InstalledArtifactError,
    _entry_lock,
    _open_regular,
    _remove_pending,
    _remove_pending_pointer,
    _require_regular,
    _tool_info,
    _windows_permissions,
    install_managed_tool,
    installed_managed_tool,
)
from codalume.managed_manifest import load_managed_manifest

_ENTRY_LIMIT = 256


@dataclass(frozen=True)
class CacheVersion:
    tool: str
    version: str
    active: bool
    generations: int
    bytes: int
    pending: bool
    pending_bytes: int


def _children(directory: Path) -> Iterator[Path]:
    try:
        entries = os.scandir(directory)
    except FileNotFoundError:
        return
    with entries:
        for index, entry in enumerate(entries):
            if index == _ENTRY_LIMIT:
                raise ManagedCacheError("The managed cache inventory exceeds its entry limit.")
            yield Path(entry.path)


def _file_size(path: Path) -> int:
    info = path.lstat()
    _require_regular(info)
    _windows_permissions(path)
    return info.st_size


def _inventory(cache: ManagedCache, tool: str, version: str) -> CacheVersion:
    entry = cache.entry(tool, version)
    executable = f"{tool}.exe" if cache.target.startswith("windows-") else tool
    _windows_permissions(entry)
    try:
        with _open_regular(entry / "active") as pointer:
            active = pointer.read(37)
    except FileNotFoundError:
        active = None
    if active is not None and _GENERATION.fullmatch(active) is None:
        raise ManagedCacheError("The managed cache activation marker is invalid.")
    generations = 0
    total = 0
    pending = False
    pending_bytes = 0
    active_found = False
    for path in _children(entry):
        name = os.fsencode(path.name)
        if _GENERATION.fullmatch(name) is not None:
            _check_directories(path, private_from=cache.directory)
            _windows_permissions(path)
            total += _file_size(path / executable)
            generations += 1
            active_found |= name == active
        elif path.name == ".pending":
            pending = True
            _check_directories(path, private_from=cache.directory)
            _windows_permissions(path)
            for staged_file in _children(path):
                if staged_file.name != executable:
                    raise ManagedCacheError("The pending cache directory contains unrelated files.")
                pending_bytes += _file_size(staged_file)
        elif path.name == ".active.pending":
            pending = True
            pending_bytes += _file_size(path)
    if active is not None and not active_found:
        raise ManagedCacheError("The active managed cache generation is missing.")
    return CacheVersion(tool, version, active_found, generations, total, pending, pending_bytes)


def cache_inventory(cache: ManagedCache) -> list[CacheVersion]:
    """Read the host target's cache without downloading or executing a tool."""
    versions = []
    for tool in load_managed_manifest():
        parent = cache.entry(tool, "0").parent.parent
        for path in _children(parent):
            version = _inventory(cache, tool, path.name)
            if version.generations or version.pending or version.active:
                versions.append(version)
    return sorted(versions, key=lambda version: (version.tool, version.version))


def prune_pending(cache: ManagedCache, item: CacheVersion) -> None:
    """Clear abandoned staging with the same exclusive lock as installer publication."""
    entry = cache.entry(item.tool, item.version)
    executable = f"{item.tool}.exe" if cache.target.startswith("windows-") else item.tool
    with _entry_lock(entry / ".lock", timeout=0, create=False):
        _check_directories(entry, private_from=cache.directory)
        _windows_permissions(entry)
        _remove_pending(entry, executable)
        _remove_pending_pointer(entry)


def cache_update(cache: ManagedCache, tool: str, *, approve: bool) -> tuple[str, int, bool]:
    """Consult only the bundled pin and install only with explicit approval."""
    entry, _, artifact = _tool_info(cache, tool)
    version = entry.parent.name
    if approve:
        install_managed_tool(cache, tool, consent=True)
        return version, artifact.size, True
    try:
        verified = installed_managed_tool(cache, tool) is not None
    except InstalledArtifactError:
        verified = False
    return version, artifact.size, verified
