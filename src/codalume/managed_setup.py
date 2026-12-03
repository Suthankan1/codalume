"""Prepare explicitly requested tools and retrieve verified tools for analysis."""

from pathlib import Path

from codalume.managed_artifacts import ManagedArtifactError
from codalume.managed_cache import ManagedCache, ManagedCacheError, locate_managed_cache
from codalume.managed_install import install_managed_tool
from codalume.managed_manifest import ManagedManifestError, load_managed_manifest
from codalume.managed_resolution import ToolResolution, resolve_managed_tool


class ManagedSetupError(Exception):
    """The requested managed tool is unavailable or cannot safely be prepared."""


def _project_cache(workspace: Path) -> ManagedCache:
    cache = locate_managed_cache()
    if cache.directory.is_relative_to(workspace.resolve()):
        raise ManagedSetupError("Choose a managed cache location outside the workspace.")
    return cache


def prepare_tool(
    tool: str, workspace: Path, *, consent: bool = False, offline: bool = False
) -> ToolResolution:
    """Return a verified cached tool or prepare it with explicit approval."""
    try:
        cache = _project_cache(workspace)
        selection = resolve_managed_tool(tool, workspace, cache=cache, pinned_only=True)
        if selection.executable is not None:
            return selection
        if offline:
            raise ManagedSetupError(f"Offline setup needs a ready cached tool. {selection.reason}")
        record = load_managed_manifest().get(tool)
        artifact = record.artifacts.get(cache.target) if record is not None else None
        if artifact is None or record is None:
            raise ManagedSetupError(selection.reason)
        if not consent:
            raise ManagedSetupError(
                f"{selection.reason} Approve the {artifact.size:,}-byte {tool} {record.version} "
                "download with --yes."
            )
        install_managed_tool(cache, tool, consent=True)
        selection = resolve_managed_tool(tool, workspace, cache=cache, pinned_only=True)
        if selection.executable is None:
            raise ManagedSetupError(selection.reason)
        return selection
    except (ManagedArtifactError, ManagedCacheError, ManagedManifestError) as error:
        raise ManagedSetupError(str(error)) from error


def require_cached_tool(tool: str, workspace: Path) -> Path:
    """Select only the verified cache for a read-only managed-mode operation."""
    try:
        selection = prepare_tool(tool, workspace, offline=True)
    except ManagedSetupError as error:
        raise ManagedSetupError(
            f"{error} Run codalume setup --tool {tool} --yes to prepare it."
        ) from error
    if selection.executable is None:
        raise ManagedSetupError(selection.reason)
    return selection.executable
