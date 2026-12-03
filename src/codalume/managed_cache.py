"""Locate and validate the per-user managed tool cache without creating it."""

import os
import platform
import re
import stat
import sysconfig
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from codalume.discovery import is_link


class ManagedCacheError(Exception):
    """The managed target or cache path cannot be used."""


class ManagedTarget(StrEnum):
    linux_x64 = "linux-x64"
    linux_arm64 = "linux-arm64"
    macos_x64 = "macos-x64"
    macos_arm64 = "macos-arm64"
    windows_x64 = "windows-x64"
    windows_arm64 = "windows-arm64"


_SYSTEMS = {"linux": "linux", "darwin": "macos", "windows": "windows"}
_ARCHITECTURES = {"amd64": "x64", "x86_64": "x64", "aarch64": "arm64", "arm64": "arm64"}
_TOOL_ID = re.compile(r"[a-z][a-z0-9-]{0,63}")
_VERSION = re.compile(r"[0-9][a-z0-9.+-]{0,62}[a-z0-9]|[0-9]")


def managed_target(*, system: str | None = None, machine: str | None = None) -> ManagedTarget:
    """Normalize the native OS and architecture for managed artifact lookup."""
    system = platform.system() if system is None else system
    if machine is None:
        if os.name == "nt" and system.lower() == "windows":
            # The CPython build tag is available even with a minimal child environment.
            machine = sysconfig.get_platform().removeprefix("win-")
        else:
            machine = platform.machine()
    os_id = _SYSTEMS.get(system.lower())
    architecture = _ARCHITECTURES.get(machine.lower())
    if os_id is None or architecture is None:
        raise ManagedCacheError(
            f"Managed tools do not support {system or 'unknown OS'}/{machine or 'unknown CPU'}. "
            "Use a compatible locally installed tool."
        )
    return ManagedTarget(f"{os_id}-{architecture}")


def _require_absolute_local(path: Path) -> None:
    if not path.is_absolute() or ".." in path.parts or path.drive.startswith("\\\\"):
        raise ManagedCacheError("Choose an absolute local cache path without parent traversal.")


def _check_directories(path: Path, *, private_from: Path, trusted_group: int | None = None) -> None:
    """Check existing components without following cache links or creating directories."""
    _require_absolute_local(path)
    for directory in (*reversed(path.parents), path):
        try:
            info = directory.lstat()
        except FileNotFoundError:
            return
        except (OSError, ValueError) as error:
            raise ManagedCacheError("Cannot inspect the managed cache path.") from error
        if is_link(info) or not stat.S_ISDIR(info.st_mode):
            raise ManagedCacheError("The managed cache path must contain only real directories.")
        if os.name != "nt":
            _check_posix_directory(
                info, private=directory.is_relative_to(private_from), trusted_group=trusted_group
            )


def _check_posix_directory(
    info: os.stat_result, *, private: bool, trusted_group: int | None = None
) -> None:
    uid = os.geteuid()
    mode = info.st_mode
    if private:
        if info.st_uid != uid or mode & 0o077:
            raise ManagedCacheError("Managed cache directories must be private to this user.")
        if mode & 0o700 != 0o700:
            raise ManagedCacheError("The user needs read, write and search access to the cache.")
    else:
        write_mask = 0o002 if info.st_gid == trusted_group else 0o022
        if info.st_uid not in (0, uid) or (mode & write_mask and not mode & stat.S_ISVTX):
            raise ManagedCacheError("Choose a location with trusted parent directories.")


@dataclass(frozen=True)
class ManagedCache:
    directory: Path
    target: ManagedTarget

    def entry(self, tool: str, version: str) -> Path:
        """Return the inert path for one version and target under the verified layout."""
        if _TOOL_ID.fullmatch(tool) is None or _VERSION.fullmatch(version) is None:
            raise ManagedCacheError("The managed tool ID or version is invalid.")
        # Prefix tool IDs to avoid Windows device names and reserved application folders.
        path = self.directory / "v1" / f"tool-{tool}" / version / ManagedTarget(self.target)
        _check_directories(path, private_from=self.directory)
        return path


def locate_managed_cache(
    *,
    target: ManagedTarget | None = None,
    home: Path | None = None,
    environ: Mapping[str, str] | None = None,
) -> ManagedCache:
    """Select a versioned, user-local layout from trusted process inputs."""
    target = managed_target() if target is None else ManagedTarget(target)
    environ = os.environ if environ is None else environ
    os_id, _, _ = target.partition("-")
    try:
        home = Path.home() if home is None else home
    except RuntimeError as error:
        raise ManagedCacheError(
            "Cannot determine the user's home directory for the cache."
        ) from error

    if os_id == "linux":
        xdg_cache = Path(environ.get("XDG_CACHE_HOME", ""))
        base = xdg_cache if xdg_cache.is_absolute() else home / ".cache"
    elif os_id == "macos":
        base = home / "Library" / "Caches"
    else:
        local_app_data = environ.get("LOCALAPPDATA")
        base = Path(local_app_data) if local_app_data else home / "AppData" / "Local"
    _require_absolute_local(base)
    directory = base / "codalume"
    _check_directories(directory, private_from=directory)
    return ManagedCache(directory, target)
