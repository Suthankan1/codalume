"""Plan project tools and report the versioned setup and readiness result."""

from dataclasses import dataclass, replace
from pathlib import Path
from typing import Literal
from uuid import uuid4

from codalume.capabilities import CAPABILITIES
from codalume.discovery import Language, SourceTree, language_of
from codalume.managed_cache import ManagedCache, ManagedCacheError
from codalume.managed_install import InstalledArtifactError, installed_managed_tool
from codalume.managed_manifest import ManagedManifestError, ManagedTool, load_managed_manifest
from codalume.managed_resolution import trusted_path_tool
from codalume.managed_setup import ManagedSetupError, _project_cache, prepare_tool

Readiness = Literal["ready", "analyzed", "missing", "unsupported", "failed", "skipped"]
Operation = Literal["setup", "status"]


@dataclass(frozen=True)
class ToolReadiness:
    tool: str
    scopes: tuple[str, ...]
    state: Readiness
    message: str
    reason: str | None = None
    download_bytes: int | None = None


def project_tool_groups(
    sources: SourceTree, languages: set[Language] | None = None
) -> dict[str, tuple[str, ...]]:
    """Combine nonempty check scopes that need the same executable."""
    observed = {language_of(file) for file in sources.files}
    groups: dict[str, list[str]] = {}
    for capability in CAPABILITIES:
        language = capability.language
        tool = capability.executable
        if (
            capability.operation == "check"
            and tool is not None
            and language in observed
            and (languages is None or language in languages)
        ):
            groups.setdefault(tool, []).append(f"{language.value}:check")
    return {tool: tuple(scopes) for tool, scopes in groups.items()}


def _inspect_tool(
    workspace: Path,
    tool: str,
    scopes: tuple[str, ...],
    cache: ManagedCache,
    record: ManagedTool | None,
) -> ToolReadiness:
    if tool == "csharpier" and record is not None:
        found = trusted_path_tool(tool, workspace) is not None
        message = (
            "Verify the local executable and runtime with codalume setup --tool csharpier."
            if found
            else f"CSharpier {record.version} and its registered .NET runtime are required."
        )
        return ToolReadiness(tool, scopes, "missing", message, "tool-missing")
    artifact = record.artifacts.get(cache.target) if record is not None else None
    if artifact is None or record is None:
        note = record.deferred_reason if record is not None else None
        return ToolReadiness(
            tool,
            scopes,
            "unsupported",
            note or "No approved managed artifact for this target.",
            "unsupported-platform",
        )
    try:
        cached = installed_managed_tool(cache, tool)
    except InstalledArtifactError:
        return ToolReadiness(
            tool,
            scopes,
            "failed",
            "Cached bytes failed verification. Approve setup to recover.",
            "integrity-failed",
            artifact.size,
        )
    except (OSError, ManagedCacheError):
        return ToolReadiness(
            tool, scopes, "failed", "Cannot read the private cache.", "tool-failed"
        )
    if cached is None:
        return ToolReadiness(
            tool,
            scopes,
            "missing",
            f"Pinned version {record.version} needs setup.",
            "tool-missing",
            artifact.size,
        )
    return ToolReadiness(tool, scopes, "ready", f"Verified cached version {record.version}.")


def inspect_project_tools(
    workspace: Path, groups: dict[str, tuple[str, ...]]
) -> list[ToolReadiness]:
    """Report readiness without running cached tool binaries or opening a download."""
    if not groups:
        return []
    try:
        manifest = load_managed_manifest()
        cache = _project_cache(workspace)
    except (ManagedCacheError, ManagedManifestError, ManagedSetupError) as error:
        return [
            ToolReadiness(tool, scopes, "failed", str(error), "tool-failed")
            for tool, scopes in groups.items()
        ]
    return [
        _inspect_tool(workspace, tool, scopes, cache, manifest.get(tool))
        for tool, scopes in groups.items()
    ]


def apply_project_setup(
    workspace: Path,
    plan: list[ToolReadiness],
    *,
    consent: bool,
    offline: bool,
    cancelled: bool = False,
) -> tuple[list[ToolReadiness], bool]:
    """Prepare authorized scopes while preserving results for completed scopes on cancellation."""
    result = []
    for item in plan:
        local_probe = item.tool == "csharpier"
        if item.download_bytes is None and not local_probe:
            result.append(item)
        elif cancelled:
            result.append(
                replace(item, state="skipped", reason="cancelled", message="Setup cancelled.")
            )
        elif not local_probe and (offline or not consent):
            reason = "offline" if offline else "consent-required"
            updated = replace(item, reason=reason) if item.state == "missing" else item
            result.append(updated)
        else:
            try:
                selection = prepare_tool(item.tool, workspace, consent=not local_probe)
            except KeyboardInterrupt:
                cancelled = True
                result.append(
                    replace(item, state="skipped", reason="cancelled", message="Setup cancelled.")
                )
            except ManagedSetupError as error:
                result.append(
                    replace(item, state="failed", reason="tool-failed", message=str(error))
                )
            else:
                origin = "cached" if selection.provenance == "managed" else "local"
                result.append(
                    replace(
                        item,
                        state="ready",
                        reason=None,
                        download_bytes=None,
                        message=f"Verified {origin} version {selection.version}.",
                    )
                )
    return result, cancelled


def tool_result(
    operation: Operation, plan: list[ToolReadiness], *, cancelled: bool = False
) -> tuple[int, dict[str, object]]:
    """Return the versioned terminal envelope and its process exit status."""
    ready = all(item.state == "ready" for item in plan)
    if cancelled:
        outcome = "cancelled"
    elif ready:
        outcome = "ready"
    else:
        outcome = "failed" if any(item.state == "failed" for item in plan) else "blocked"
    coverage = [
        {
            "id": scope,
            "state": item.state,
            "message": item.message,
            **({"reason": item.reason} if item.reason is not None else {}),
        }
        for item in plan
        for scope in item.scopes
    ]
    downloads = [
        {"tool": item.tool, "bytes": item.download_bytes}
        for item in plan
        if item.download_bytes is not None
    ]
    return (0 if ready and not cancelled else 2), {
        "schema_version": 1,
        "request_id": uuid4().hex,
        "operation": operation,
        "sequence": 0,
        "event": "result",
        "result": {"outcome": outcome, "coverage": coverage},
        "extensions": {"downloads": downloads},
    }
