"""Verify managed release bytes and prepare a native executable in private staging."""

import gzip
import hashlib
import http.client
import os
import stat
import tarfile
import zipfile
import zlib
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from typing import BinaryIO
from urllib.parse import urljoin, urlsplit

from codalume.managed_cache import ManagedTarget
from codalume.managed_manifest import ApprovedArtifact, load_managed_manifest

_DOWNLOAD_HOSTS = {
    "github.com": frozenset({"github.com", "release-assets.githubusercontent.com"}),
    "go.dev": frozenset({"go.dev", "dl.google.com"}),
}
_REDIRECT_CODES = frozenset({301, 302, 303, 307, 308})
_MAX_REDIRECTS = 3
_IO_TIMEOUT = 10
_TRANSFER_SECONDS = 120
_SDK_TRANSFER_SECONDS = 360
_CHUNK_SIZE = 64 * 1024
_MAX_EXPANDED_BYTES = 128 * 1024 * 1024
_MAX_SDK_BYTES = 512 * 1024 * 1024
_MAX_SDK_ENTRIES = 25_000


class ManagedArtifactError(Exception):
    """Safe to display without including transport URLs or server response bodies."""


def _download_target(url: str, allowed_hosts: frozenset[str]) -> tuple[str, str]:
    try:
        parts = urlsplit(url)
    except ValueError:
        raise ManagedArtifactError("The artifact server returned an invalid redirect.") from None
    if (
        parts.scheme != "https"
        or parts.netloc not in allowed_hosts
        or not parts.path.startswith("/")
        or parts.fragment
    ):
        raise ManagedArtifactError(
            "The artifact download or redirect is outside approved HTTPS hosts."
        )
    path = parts.path + ("?" + parts.query if parts.query else "")
    return parts.netloc, path


def _remaining(deadline: float) -> float:
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise ManagedArtifactError("The managed artifact download timed out. Retry setup.")
    return min(remaining, _IO_TIMEOUT)


def _read_verified(
    response: http.client.HTTPResponse,
    artifact: ApprovedArtifact,
    destination: Path,
    deadline: float,
) -> None:
    length = response.getheader("Content-Length")
    if length is not None and length != str(artifact.size):
        raise ManagedArtifactError(
            "The managed artifact size does not match the approved manifest."
        )
    if response.getheader("Content-Encoding", "identity") != "identity":
        raise ManagedArtifactError("The artifact server used an unexpected content encoding.")
    count = 0
    digest = hashlib.sha256()
    with destination.open("xb") as output:
        while True:
            _remaining(deadline)
            chunk = response.read1(min(_CHUNK_SIZE, artifact.size - count + 1))
            if not chunk:
                break
            count += len(chunk)
            if count > artifact.size:
                raise ManagedArtifactError("The managed artifact exceeded its approved size.")
            digest.update(chunk)
            output.write(chunk)
    _remaining(deadline)
    if count != artifact.size or digest.hexdigest() != artifact.sha256:
        raise ManagedArtifactError("The managed artifact failed its size or SHA-256 verification.")


def _download(artifact: ApprovedArtifact, destination: Path) -> None:
    duration = _SDK_TRANSFER_SECONDS if artifact.format.startswith("go-sdk-") else _TRANSFER_SECONDS
    deadline = monotonic() + duration
    url = artifact.url
    try:
        allowed_hosts = _DOWNLOAD_HOSTS.get(urlsplit(url).netloc, frozenset())
        for _ in range(_MAX_REDIRECTS + 1):
            host, path = _download_target(url, allowed_hosts)
            with closing(http.client.HTTPSConnection(host, timeout=_remaining(deadline))) as client:
                client.request("GET", path, headers={"Accept-Encoding": "identity"})
                with client.getresponse() as response:
                    if response.status in _REDIRECT_CODES:
                        location = response.getheader("Location")
                        if not location:
                            raise ManagedArtifactError(
                                "The artifact server omitted the redirect location."
                            )
                        url = urljoin(url, location)
                        continue
                    if response.status != 200:
                        raise ManagedArtifactError(
                            f"The artifact server returned HTTP {response.status}."
                        )
                    _read_verified(response, artifact, destination, deadline)
                    return
    except TimeoutError:
        raise ManagedArtifactError(
            "The managed artifact download timed out. Retry setup."
        ) from None
    except (OSError, http.client.HTTPException, ValueError):
        raise ManagedArtifactError(
            "Could not download the managed tool. Check HTTPS connectivity or use a local tool."
        ) from None
    raise ManagedArtifactError("The artifact server exceeded the approved redirect limit.")


def _copy_bounded(source: BinaryIO, destination: Path, limit: int) -> int:
    count = 0
    with destination.open("xb") as output:
        while chunk := source.read(min(_CHUNK_SIZE, limit - count + 1)):
            count += len(chunk)
            if count > limit:
                raise ManagedArtifactError("The expanded artifact exceeds its size limit.")
            output.write(chunk)
    return count


def _extract_zip(
    archive: Path, binary: Path, member_name: str, *, helper_bundle: bool = False
) -> None:
    with zipfile.ZipFile(archive) as packed:
        entries = packed.infolist()
        expected = {member_name}
        if helper_bundle:
            expected.update(("metadata.json", "LICENSE-Codalume.txt", "LICENSE-Go.txt"))
        if len(entries) != len(expected):
            member_kind = "entries" if helper_bundle else "executable"
            raise ManagedArtifactError(
                f"The tool archive must contain only the expected {member_kind}."
            )
        if {entry.orig_filename for entry in entries} != expected:
            raise ManagedArtifactError("The tool archive contains an unsafe or unexpected entry.")
        for entry in entries:
            mode = stat.S_IFMT(entry.external_attr >> 16)
            limit = _MAX_EXPANDED_BYTES if entry.orig_filename == member_name else 64 * 1024
            if (
                entry.is_dir()
                or mode not in (0, stat.S_IFREG)
                or entry.external_attr & stat.FILE_ATTRIBUTE_REPARSE_POINT
                or entry.flag_bits & 1
                or not 0 < entry.file_size <= limit
            ):
                raise ManagedArtifactError(
                    "The tool archive contains an unsafe or unexpected entry."
                )
        entry = packed.getinfo(member_name)
        with packed.open(entry) as source:
            if _copy_bounded(source, binary, entry.file_size) != entry.file_size:
                raise ManagedArtifactError("The archived executable size is inconsistent.")


def _extract_tar(archive: Path, binary: Path, directory_name: str, executable: str) -> None:
    uncompressed = binary.parent / "archive.tar"
    with gzip.open(archive, "rb") as stream:
        _copy_bounded(stream, uncompressed, _MAX_EXPANDED_BYTES)

    seen_directory = False
    seen_binary = False
    with tarfile.open(uncompressed, mode="r:") as packed:
        for entry in packed:
            if entry.isdir() and entry.name == directory_name and not seen_directory:
                seen_directory = True
                continue
            if (
                seen_binary
                or entry.name != f"{directory_name}/{executable}"
                or entry.type not in (tarfile.REGTYPE, tarfile.AREGTYPE)
                or entry.issparse()
                or not 0 < entry.size <= _MAX_EXPANDED_BYTES
            ):
                raise ManagedArtifactError(
                    "The tool archive contains an unsafe or unexpected entry."
                )
            source = packed.extractfile(entry)
            if source is None:
                raise ManagedArtifactError("The tool archive has no readable executable.")
            with source:
                if _copy_bounded(source, binary, entry.size) != entry.size:
                    raise ManagedArtifactError("The archived executable size is inconsistent.")
            seen_binary = True
    if not seen_binary:
        raise ManagedArtifactError("The tool archive is missing its expected executable.")


def _safe_sdk_path(name: str) -> bool:
    components = name.removesuffix("/").split("/")
    return (
        components[0] == "go"
        and all(part not in {"", ".", ".."} for part in components)
        and not any(character in name for character in ("\\", "\x00", ":"))
    )


def _go_sdk_zip(archive: Path, binary: Path) -> None:
    with zipfile.ZipFile(archive) as packed:
        entries = packed.infolist()
        if (
            len(entries) > _MAX_SDK_ENTRIES
            or sum(entry.file_size for entry in entries) > _MAX_SDK_BYTES
        ):
            raise ManagedArtifactError("The Go archive exceeds its entry or expansion limit.")
        selected = None
        for entry in entries:
            mode = stat.S_IFMT(entry.external_attr >> 16)
            if (
                not _safe_sdk_path(entry.orig_filename)
                or mode not in (0, stat.S_IFDIR, stat.S_IFREG)
                or entry.external_attr & stat.FILE_ATTRIBUTE_REPARSE_POINT
                or entry.flag_bits & 1
            ):
                raise ManagedArtifactError("The Go archive contains an unsafe entry.")
            if entry.orig_filename == "go/bin/gofmt.exe":
                if selected is not None or mode == stat.S_IFDIR:
                    raise ManagedArtifactError(
                        "The Go archive contains an ambiguous formatter entry."
                    )
                selected = entry
        if selected is None or not 0 < selected.file_size <= _MAX_EXPANDED_BYTES:
            raise ManagedArtifactError("The Go archive is missing its expected formatter.")
        with packed.open(selected) as source:
            if _copy_bounded(source, binary, selected.file_size) != selected.file_size:
                raise ManagedArtifactError("The archived formatter size is inconsistent.")


def _go_sdk_tar(archive: Path, binary: Path) -> None:
    uncompressed = binary.parent / "go-sdk.tar"
    with gzip.open(archive, "rb") as stream:
        _copy_bounded(stream, uncompressed, _MAX_SDK_BYTES)
    selected = None
    with tarfile.open(uncompressed, mode="r:") as packed:
        for index, entry in enumerate(packed, start=1):
            if index > _MAX_SDK_ENTRIES:
                raise ManagedArtifactError("The Go archive exceeds its entry limit.")
            if (
                not _safe_sdk_path(entry.name)
                or entry.type not in (tarfile.REGTYPE, tarfile.AREGTYPE, tarfile.DIRTYPE)
                or entry.issparse()
            ):
                raise ManagedArtifactError("The Go archive contains an unsafe entry.")
            if entry.name == "go/bin/gofmt":
                if selected is not None or not entry.isfile():
                    raise ManagedArtifactError(
                        "The Go archive contains an ambiguous formatter entry."
                    )
                selected = entry
        if selected is None or not 0 < selected.size <= _MAX_EXPANDED_BYTES:
            raise ManagedArtifactError("The Go archive is missing its expected formatter.")
        source = packed.extractfile(selected)
        if source is None:
            raise ManagedArtifactError("The Go archive has no readable formatter.")
        with source:
            if _copy_bounded(source, binary, selected.size) != selected.size:
                raise ManagedArtifactError("The archived formatter size is inconsistent.")


def _stage(artifact: ApprovedArtifact, directory: Path, executable: str) -> Path:
    archive = directory / "download.partial"
    _download(artifact, archive)
    binary = directory / "binary.partial"
    try:
        if artifact.format in {"zip", "go-helper-zip"}:
            _extract_zip(
                archive, binary, executable, helper_bundle=artifact.format == "go-helper-zip"
            )
        elif artifact.format == "tar.gz":
            _extract_tar(archive, binary, artifact.name.removesuffix(".tar.gz"), executable)
        elif artifact.format == "go-sdk-zip":
            _go_sdk_zip(archive, binary)
        elif artifact.format == "go-sdk-tar.gz":
            _go_sdk_tar(archive, binary)
        else:
            binary = archive
        binary.chmod(0o700)
        destination = directory / executable
        os.replace(binary, destination)
        return destination
    except (OSError, EOFError, tarfile.TarError, zipfile.BadZipFile, RuntimeError, zlib.error):
        raise ManagedArtifactError("Could not safely prepare the verified tool archive.") from None


@contextmanager
def stage_managed_artifact(
    tool: str, target: ManagedTarget, *, consent: bool = False, offline: bool = False
) -> Iterator[Path]:
    """Yield only verified, privately staged bytes for later cache publication."""
    if offline:
        raise ManagedArtifactError(
            "Offline mode cannot download tools. Use a compatible local tool."
        )
    if not consent:
        raise ManagedArtifactError("Explicit approval is required to download a managed tool.")
    record = load_managed_manifest().get(tool)
    if record is None:
        raise ManagedArtifactError("This tool has no approved managed entry.")
    artifact = record.artifacts.get(target)
    if artifact is None:
        raise ManagedArtifactError(
            record.deferred_reason or "This target has no approved artifact."
        )
    suffix = ".exe" if target.startswith("windows-") else ""
    with TemporaryDirectory(prefix="codalume-artifact-") as temporary:
        yield _stage(artifact, Path(temporary), f"{tool}{suffix}")
