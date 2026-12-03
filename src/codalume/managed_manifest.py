"""Load the approved managed artifacts bundled with the installed Codalume package."""

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from importlib.resources import files
from types import MappingProxyType
from typing import Literal
from urllib.parse import quote

from codalume.managed_cache import ManagedTarget

_FILENAME = "managed_artifacts_v1.json"
_MAX_MANIFEST_BYTES = 64 * 1024
_MAX_ARTIFACT_BYTES = 128 * 1024 * 1024
_VERSION = re.compile(r"[0-9]+(?:\.[0-9]+){2}(?:a[0-9]+|-[a-z0-9]+(?:[.-][a-z0-9]+)*)?")
_DIGEST = re.compile(r"[0-9a-f]{64}")
_TOOL_IDS = frozenset(
    {
        "ruff",
        "biome",
        "gofmt",
        "codalume-go-readability",
        "google-java-format",
        "terraform",
        "csharpier",
    }
)
_RUFF_TARGETS = {
    "linux": "unknown-linux-gnu.tar.gz",
    "macos": "apple-darwin.tar.gz",
    "windows": "pc-windows-msvc.zip",
}
_BIOME_TARGETS = {"linux": "linux", "macos": "darwin", "windows": "win32"}
_JAVA_NATIVE_TARGETS = {
    ManagedTarget.linux_x64: "linux-x86-64",
    ManagedTarget.linux_arm64: "linux-arm64",
    ManagedTarget.macos_arm64: "darwin-arm64",
    ManagedTarget.windows_x64: "windows-x86-64.exe",
}
_GO_SYSTEM = {"linux": "linux", "macos": "darwin", "windows": "windows"}
_GO_HELPER_TARGETS = frozenset(
    {
        ManagedTarget.linux_x64,
        ManagedTarget.linux_arm64,
        ManagedTarget.macos_arm64,
        ManagedTarget.windows_x64,
    }
)

ArtifactFormat = Literal["raw", "zip", "tar.gz", "go-sdk-zip", "go-sdk-tar.gz", "go-helper-zip"]


class ManagedManifestError(Exception):
    """The installed manifest is missing or invalid."""


@dataclass(frozen=True)
class ApprovedArtifact:
    name: str
    url: str
    sha256: str
    size: int
    format: ArtifactFormat
    binary_sha256: str


@dataclass(frozen=True)
class ManagedTool:
    version: str
    license: str
    runtime: str
    artifacts: Mapping[ManagedTarget, ApprovedArtifact]
    deferred_reason: str | None


def _unique_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    values: dict[str, object] = {}
    for key, value in pairs:
        if key in values:
            raise ManagedManifestError("The installed tool manifest contains duplicate keys.")
        values[key] = value
    return values


def _release_asset(
    tool: str, version: str, target: ManagedTarget
) -> tuple[str, str, ArtifactFormat]:
    os_id, _, arch = target.partition("-")
    if tool == "ruff":
        rust_arch = "x86_64" if arch == "x64" else "aarch64"
        name = f"ruff-{rust_arch}-{_RUFF_TARGETS[os_id]}"
        artifact_format: ArtifactFormat = "zip" if os_id == "windows" else "tar.gz"
        return (
            name,
            f"https://github.com/astral-sh/ruff/releases/download/{version}/{name}",
            artifact_format,
        )
    if tool == "biome":
        suffix = ".exe" if os_id == "windows" else ""
        name = f"biome-{_BIOME_TARGETS[os_id]}-{arch}{suffix}"
        tag = quote(f"@biomejs/biome@{version}", safe="/")
        return name, f"https://github.com/biomejs/biome/releases/download/{tag}/{name}", "raw"
    if tool == "google-java-format" and target in _JAVA_NATIVE_TARGETS:
        name = f"google-java-format_{_JAVA_NATIVE_TARGETS[target]}"
        return (
            name,
            f"https://github.com/google/google-java-format/releases/download/v{version}/{name}",
            "raw",
        )
    if tool == "gofmt":
        go_os = _GO_SYSTEM[os_id]
        go_arch = "amd64" if arch == "x64" else "arm64"
        suffix = "zip" if os_id == "windows" else "tar.gz"
        archive_format: ArtifactFormat = "go-sdk-zip" if os_id == "windows" else "go-sdk-tar.gz"
        name = f"go{version}.{go_os}-{go_arch}.{suffix}"
        return name, f"https://go.dev/dl/{name}", archive_format
    if tool == "codalume-go-readability" and version == "0.1.0a3" and target in _GO_HELPER_TARGETS:
        name = f"{tool}-{version}-afc32e259f38-{target}.zip"
        return (
            name,
            f"https://github.com/Suthankan1/codalume/releases/download/go-helper-v0.1.0-alpha.3/{name}",
            "go-helper-zip",
        )
    raise ManagedManifestError(f"No approved upstream artifact source for {tool}.")


def _artifact(tool: str, version: str, target: ManagedTarget, raw: object) -> ApprovedArtifact:
    if not isinstance(raw, dict) or raw.keys() != {
        "name",
        "url",
        "sha256",
        "size",
        "format",
        "binary_sha256",
    }:
        raise ManagedManifestError(f"Incomplete or unexpected artifact fields for {tool}/{target}.")
    name, url, artifact_format = _release_asset(tool, version, target)
    if (raw["name"], raw["url"], raw["format"]) != (name, url, artifact_format):
        raise ManagedManifestError(f"Unapproved artifact identity or URL for {tool}/{target}.")
    digest, size, binary_digest = raw["sha256"], raw["size"], raw["binary_sha256"]
    if not isinstance(digest, str) or _DIGEST.fullmatch(digest) is None:
        raise ManagedManifestError(f"Invalid SHA-256 for {tool}/{target}.")
    if type(size) is not int or not 0 < size <= _MAX_ARTIFACT_BYTES:
        raise ManagedManifestError(f"Invalid artifact size for {tool}/{target}.")
    if (
        not isinstance(binary_digest, str)
        or _DIGEST.fullmatch(binary_digest) is None
        or (artifact_format == "raw" and binary_digest != digest)
    ):
        raise ManagedManifestError(f"Invalid executable SHA-256 for {tool}/{target}.")
    return ApprovedArtifact(name, url, digest, size, artifact_format, binary_digest)


def _tool(tool: str, raw: object) -> ManagedTool:
    required = {"version", "license", "runtime", "artifacts"}
    if not isinstance(raw, dict) or raw.keys() - {"deferred_reason"} != required:
        raise ManagedManifestError(f"Incomplete or unexpected manifest metadata for {tool}.")
    version, license_id, runtime = raw["version"], raw["license"], raw["runtime"]
    if not isinstance(version, str) or _VERSION.fullmatch(version) is None:
        raise ManagedManifestError(f"Invalid version for {tool}.")
    if not all(isinstance(value, str) and value.strip() for value in (license_id, runtime)):
        raise ManagedManifestError(f"Missing license or runtime metadata for {tool}.")

    targets = raw["artifacts"]
    if not isinstance(targets, dict) or targets.keys() - set(ManagedTarget):
        raise ManagedManifestError(f"Unknown or missing target mapping for {tool}.")
    reason = raw.get("deferred_reason")
    if "deferred_reason" in raw and (not isinstance(reason, str) or not reason.strip()):
        raise ManagedManifestError(f"Invalid deferral explanation for {tool}.")
    if targets.keys() != set(ManagedTarget) and reason is None:
        raise ManagedManifestError(
            f"Every omitted target requires an explicit deferral for {tool}."
        )
    artifacts = {
        target: _artifact(tool, version, target, targets[target])
        for target in ManagedTarget
        if target in targets
    }
    return ManagedTool(version, license_id, runtime, MappingProxyType(artifacts), reason)


def _parse_manifest(content: bytes) -> Mapping[str, ManagedTool]:
    if len(content) > _MAX_MANIFEST_BYTES:
        raise ManagedManifestError("The installed tool manifest exceeds its size limit.")
    try:
        raw = json.loads(content.decode("utf-8"), object_pairs_hook=_unique_keys)
    except (ValueError, RecursionError) as error:
        raise ManagedManifestError(
            "The installed tool manifest is not valid UTF-8 JSON."
        ) from error
    if (
        not isinstance(raw, dict)
        or raw.keys() != {"schema_version", "tools"}
        or type(raw["schema_version"]) is not int
        or raw["schema_version"] != 1
    ):
        raise ManagedManifestError("Unsupported or invalid installed tool manifest schema.")
    tools = raw["tools"]
    if not isinstance(tools, dict) or tools.keys() != _TOOL_IDS:
        raise ManagedManifestError("The installed manifest has unknown or missing managed tools.")
    return MappingProxyType({name: _tool(name, entry) for name, entry in tools.items()})


def load_managed_manifest() -> Mapping[str, ManagedTool]:
    """Read and validate the shipped manifest without consulting repo configuration."""
    try:
        with files("codalume").joinpath(_FILENAME).open("rb") as manifest:
            return _parse_manifest(manifest.read(_MAX_MANIFEST_BYTES + 1))
    except OSError as error:
        raise ManagedManifestError("Cannot read the installed tool manifest.") from error
