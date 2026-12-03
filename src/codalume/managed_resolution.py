"""Select compatible managed-mode tools without downloading or changing PATH."""

import json
import os
import re
import stat
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory, gettempdir
from typing import Literal

from codalume.managed_cache import (
    ManagedCache,
    ManagedCacheError,
    _check_directories,
    locate_managed_cache,
)
from codalume.managed_install import installed_managed_tool
from codalume.managed_manifest import load_managed_manifest
from codalume.tool_process import ToolOutputError, run_tool

Provenance = Literal["override", "path", "managed"]
_VERSION_REPORT = {
    "ruff": re.compile(rb"ruff ([0-9]+\.[0-9]+\.[0-9]+)"),
    "biome": re.compile(rb"Version: ([0-9]+\.[0-9]+\.[0-9]+)"),
    "google-java-format": re.compile(rb"google-java-format: Version ([0-9]+\.[0-9]+\.[0-9]+)"),
    "terraform": re.compile(rb"([0-9]+\.[0-9]+\.[0-9]+)"),
    "gofmt": re.compile(rb"([0-9]+\.[0-9]+\.[0-9]+)"),
    "csharpier": re.compile(rb"([0-9]+\.[0-9]+\.[0-9]+)"),
}
_PROBE_ENV = frozenset({"SYSTEMROOT", "WINDIR"})
_CACHE_DIGEST_TOOLS = frozenset({"gofmt", "codalume-go-readability"})


@dataclass(frozen=True)
class ToolResolution:
    executable: Path | None
    provenance: Provenance | None
    version: str | None
    reason: str


class _CandidateError(Exception):
    pass


def _local_admin_group() -> int | None:
    if sys.platform != "darwin":
        return None
    import grp

    try:
        return grp.getgrnam("admin").gr_gid
    except KeyError:
        return None


def _local_candidate(path: Path, workspace: Path, root: Path) -> Path:
    if not path.is_absolute() or path.drive.startswith("\\\\") or ".." in path.parts:
        raise _CandidateError("Use an absolute local executable path.")
    if path.is_relative_to(workspace) or path.is_relative_to(root):
        raise _CandidateError("Executables inside the workspace are excluded.")
    try:
        resolved = path.resolve(strict=True)
        if resolved.is_relative_to(root) or path.parent.resolve().is_relative_to(root):
            raise _CandidateError("Executables inside the workspace are excluded.")
        info = resolved.stat()
        if not stat.S_ISREG(info.st_mode) or not os.access(resolved, os.X_OK):
            raise _CandidateError("The selected file is not executable.")
        admin_group = _local_admin_group()
        _check_directories(resolved.parent, private_from=resolved, trusted_group=admin_group)
        if os.name == "nt":
            from codalume.windows_cache_security import verify_windows_cache_directory

            verify_windows_cache_directory(resolved.parent)
            verify_windows_cache_directory(resolved)
        else:
            write_mask = 0o002 if info.st_gid == admin_group else 0o022
            if info.st_uid not in (0, os.geteuid()) or info.st_mode & write_mask:
                raise _CandidateError("The executable can be modified by another account.")
    except FileNotFoundError:
        raise _CandidateError("The executable was not found.") from None
    except (OSError, RuntimeError, ManagedCacheError):
        raise _CandidateError("The executable location could not be trusted.") from None
    return resolved


def _version(path: Path, tool: str, root: Path) -> str:
    try:
        temp_root = Path(gettempdir()).resolve()
        if temp_root.is_relative_to(root):
            raise _CandidateError("Choose a temporary directory outside the workspace.")
        env = {key: value for key, value in os.environ.items() if key.upper() in _PROBE_ENV}
        arguments = ["--version"]
        probe = path
        if tool == "terraform":
            arguments = ["version", "-json"]
            env.update(CHECKPOINT_DISABLE="1", TF_CLI_CONFIG_FILE=os.devnull)
        if tool == "csharpier":
            env["DOTNET_CLI_TELEMETRY_OPTOUT"] = "1"
        if tool == "gofmt":
            companion = "go.exe" if os.name == "nt" else "go"
            probe = _local_candidate(path.with_name(companion), root, root)
            arguments = ["version", str(path)]
            env.update(GOENV="off", GOTOOLCHAIN="local", GOPROXY="off", GOSUMDB="off", GOWORK="off")
        with TemporaryDirectory(prefix="codalume-probe-", dir=temp_root) as directory:
            result = run_tool(
                [str(probe), *arguments],
                cwd=Path(directory),
                env=env,
                timeout=3,
            )
    except subprocess.TimeoutExpired:
        raise _CandidateError(f"The {tool} version probe timed out.") from None
    except (OSError, ToolOutputError, ValueError):
        raise _CandidateError(f"The {tool} version probe could not run.") from None
    report, unexpected = (
        (result.stderr, result.stdout)
        if tool == "google-java-format"
        else (result.stdout, result.stderr)
    )
    limit = 4096 if tool in {"terraform", "gofmt"} else 256
    if tool == "csharpier" and result.returncode:
        raise _CandidateError(
            "CSharpier could not start. Verify that the registered .NET runtime matches "
            "the installed CSharpier tool target and your architecture."
        )
    if result.returncode or unexpected or len(report) > limit:
        raise _CandidateError(f"The {tool} version probe returned an unexpected response.")
    if tool == "terraform":
        report = _terraform_version(report)
    if tool == "gofmt":
        prefix = os.fsencode(path) + b": go"
        if not report.startswith(prefix):
            raise _CandidateError("Go did not report the version of the selected formatter.")
        report = report.removeprefix(prefix)
    match = _VERSION_REPORT[tool].fullmatch(report.strip())
    if match is None:
        raise _CandidateError(f"The {tool} version probe returned an unexpected response.")
    return match[1].decode("ascii")


def _terraform_version(report: bytes) -> bytes:
    try:
        value = json.loads(report)
        version = value["terraform_version"]
        if not isinstance(version, str) or value["provider_selections"] != {}:
            raise ValueError
        return version.encode("ascii")
    except (KeyError, TypeError, ValueError, RecursionError):
        raise _CandidateError("Terraform returned an unexpected version response.") from None


def _compatible(path: Path, tool: str, expected: str, root: Path) -> str:
    version = _version(path, tool, root)
    if version != expected:
        raise _CandidateError(f"Found {tool} {version}. Managed mode requires {expected}.")
    return version


def trusted_path_tool(tool: str, workspace: Path) -> Path | None:
    """Find a trusted platform executable outside the workspace without probing it."""
    filename = f"{tool}.exe" if os.name == "nt" else tool
    root = workspace.resolve()
    for entry in os.get_exec_path()[:128]:
        try:
            return _local_candidate(Path(entry) / filename, workspace, root)
        except _CandidateError:
            continue
    return None


def trusted_git(workspace: Path) -> str | None:
    """Choose Git outside the workspace for managed-mode discovery."""
    path = trusted_path_tool("git", workspace)
    return str(path) if path is not None else None


def has_managed_version_probe(tool: str) -> bool:
    """Return whether this tool has an approved managed compatibility probe."""
    return tool in _VERSION_REPORT


def _cache_resolution(
    tool: str, expected: str, root: Path, cache: ManagedCache | None, prior_reason: str
) -> ToolResolution:
    try:
        cache = locate_managed_cache() if cache is None else cache
        installed = installed_managed_tool(cache, tool)
        if installed is None:
            raise ManagedCacheError(f"Verified {tool} {expected} is missing. Run approved setup.")
        path = _local_candidate(installed, root, root)
        # A pinned executable digest identifies artifacts without a standalone version probe.
        version = (
            expected if tool in _CACHE_DIGEST_TOOLS else _compatible(path, tool, expected, root)
        )
    except (_CandidateError, ManagedCacheError) as error:
        return ToolResolution(None, None, None, f"{prior_reason}{error}")
    except OSError:
        return ToolResolution(
            None, None, None, f"{prior_reason}Cannot read the managed tool cache."
        )
    return ToolResolution(
        path, "managed", version, f"{prior_reason}Using the verified pinned cache."
    )


def resolve_managed_tool(
    tool: str,
    workspace: Path,
    *,
    override: Path | None = None,
    cache: ManagedCache | None = None,
    pinned_only: bool = False,
) -> ToolResolution:
    """Use a trusted override, then compatible PATH, then verified cache in managed mode."""
    record = load_managed_manifest().get(tool)
    if record is None or (tool not in _VERSION_REPORT and tool not in _CACHE_DIGEST_TOOLS):
        return ToolResolution(None, None, None, "This tool has no managed version probe.")
    workspace = workspace.absolute()
    root = workspace.resolve()
    if pinned_only or tool == "codalume-go-readability":
        if override is not None:
            return ToolResolution(
                None, None, None, "Pinned-only resolution cannot use an override."
            )
        return _cache_resolution(tool, record.version, root, cache, "")
    if override is not None:
        try:
            path = _local_candidate(override, workspace, root)
            version = _compatible(path, tool, record.version, root)
        except _CandidateError as error:
            return ToolResolution(None, None, None, f"Tool override rejected. {error}")
        return ToolResolution(
            path, "override", version, "Using the explicitly selected executable."
        )

    filename = f"{tool}.exe" if os.name == "nt" else tool
    reason = ""
    for entry in os.get_exec_path()[:128]:
        base = Path(entry)
        if not base.is_absolute() or base.drive.startswith("\\\\"):
            continue
        candidate = base / filename
        if candidate.is_relative_to(workspace) or candidate.is_relative_to(root):
            reason = "Skipped a workspace PATH entry. "
            continue
        try:
            candidate.lstat()
            path = _local_candidate(candidate, workspace, root)
            version = _compatible(path, tool, record.version, root)
        except FileNotFoundError:
            continue
        except OSError:
            reason = "Could not inspect a PATH executable. "
            continue
        except _CandidateError as error:
            reason = f"{error} "
            continue
        return ToolResolution(path, "path", version, f"{reason}Using a compatible PATH executable.")
    if not record.artifacts and record.deferred_reason:
        return ToolResolution(None, None, None, f"{reason}{record.deferred_reason}")
    return _cache_resolution(tool, record.version, root, cache, reason)
