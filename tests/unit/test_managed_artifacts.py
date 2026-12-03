import hashlib
import io
import os
import stat
import tarfile
import zipfile
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

import pytest

from codalume import managed_artifacts
from codalume.managed_artifacts import ManagedArtifactError, stage_managed_artifact
from codalume.managed_cache import ManagedTarget
from codalume.managed_manifest import ApprovedArtifact, ArtifactFormat, ManagedTool

_URL = "https://github.com/astral-sh/ruff/releases/download/0.17.6/ruff-fixture"
_PAYLOAD = b"fixture executable bytes"


class FakeResponse(io.BytesIO):
    def __init__(
        self, body: bytes = b"", *, status: int = 200, headers: dict | None = None
    ) -> None:
        super().__init__(body)
        self.status = status
        self.headers = headers or {}

    def getheader(self, name: str, default: str | None = None) -> str | None:
        return self.headers.get(name, default)


@pytest.fixture
def configure_http(
    monkeypatch: pytest.MonkeyPatch,
) -> Callable[..., list[tuple[str, str, str, dict[str, str]]]]:
    def configure(*responses: FakeResponse | BaseException):
        pending = iter(responses)
        requests: list[tuple[str, str, str, dict[str, str]]] = []

        def connect(host: str, *, timeout: float) -> SimpleNamespace:
            assert 0 < timeout <= 10

            def request(method: str, path: str, *, headers: dict[str, str]) -> None:
                requests.append((host, method, path, headers))

            def getresponse() -> FakeResponse:
                response = next(pending)
                if isinstance(response, BaseException):
                    raise response
                return response

            return SimpleNamespace(request=request, getresponse=getresponse, close=lambda: None)

        monkeypatch.setattr(managed_artifacts.http.client, "HTTPSConnection", connect)
        return requests

    return configure


@pytest.fixture
def configure_manifest(monkeypatch: pytest.MonkeyPatch) -> Callable[..., None]:
    def configure(
        body: bytes,
        artifact_format: ArtifactFormat = "raw",
        name: str = "ruff-fixture",
        target: ManagedTarget = ManagedTarget.macos_arm64,
    ) -> None:
        artifact = ApprovedArtifact(
            name,
            _URL,
            hashlib.sha256(body).hexdigest(),
            len(body),
            artifact_format,
            hashlib.sha256(_PAYLOAD).hexdigest(),
        )
        tools = {"ruff": ManagedTool("0.17.6", "MIT", "standalone", {target: artifact}, None)}
        monkeypatch.setattr(managed_artifacts, "load_managed_manifest", lambda: tools)

    return configure


def test_verified_download_follows_only_approved_hosts_and_cleans_staging(
    configure_http: Callable, configure_manifest: Callable
) -> None:
    configure_manifest(_PAYLOAD)
    requests = configure_http(
        FakeResponse(
            status=302,
            headers={"Location": "https://release-assets.githubusercontent.com/release?t=fixture"},
        ),
        FakeResponse(_PAYLOAD, headers={"Content-Length": str(len(_PAYLOAD))}),
    )
    with stage_managed_artifact("ruff", ManagedTarget.macos_arm64, consent=True) as executable:
        assert executable.name == "ruff"
        assert executable.read_bytes() == _PAYLOAD
        if os.name == "posix":
            assert stat.S_IMODE(executable.stat().st_mode) == 0o700
    assert not executable.parent.exists()
    assert [request[0] for request in requests] == [
        "github.com",
        "release-assets.githubusercontent.com",
    ]
    assert all(row[1] == "GET" and row[3] == {"Accept-Encoding": "identity"} for row in requests)


@pytest.mark.parametrize("extra", ["", "../LICENSE-Go.txt", "duplicate"])
def test_go_helper_bundle_extracts_only_the_executable(tmp_path: Path, extra: str) -> None:
    archive = tmp_path / "helper.zip"
    binary = tmp_path / "extracted"
    name = "codalume-go-readability"
    with zipfile.ZipFile(archive, "w") as packed:
        packed.writestr(name, _PAYLOAD)
        packed.writestr("metadata.json", b"{}")
        packed.writestr("LICENSE-Codalume.txt", b"fixture")
        packed.writestr("LICENSE-Go.txt", b"fixture")
        if extra == "duplicate":
            with pytest.warns(UserWarning, match="Duplicate name"):
                packed.writestr("LICENSE-Go.txt", b"duplicate")
        elif extra:
            packed.writestr(extra, b"unexpected")
    if extra:
        with pytest.raises(ManagedArtifactError, match="expected entries"):
            managed_artifacts._extract_zip(archive, binary, name, helper_bundle=True)
        assert not binary.exists()
    else:
        managed_artifacts._extract_zip(archive, binary, name, helper_bundle=True)
        assert binary.read_bytes() == _PAYLOAD
        assert set(tmp_path.iterdir()) == {archive, binary}


@pytest.mark.parametrize(
    "location",
    [
        "http://release-assets.githubusercontent.com/file",
        "https://example.com/file",
        "https://github.com@elsewhere.example/file",
        "https://github.com:9443/file",
    ],
)
def test_unapproved_redirect_never_receives_a_request(
    location: str, configure_http: Callable, configure_manifest: Callable
) -> None:
    configure_manifest(_PAYLOAD)
    requests = configure_http(FakeResponse(status=302, headers={"Location": location}))
    with pytest.raises(ManagedArtifactError, match="outside approved HTTPS hosts"):
        with stage_managed_artifact("ruff", ManagedTarget.macos_arm64, consent=True):
            pytest.fail("unexpected successful staging")
    assert len(requests) == 1


def test_redirect_count_is_bounded(configure_http: Callable, configure_manifest: Callable) -> None:
    configure_manifest(_PAYLOAD)
    requests = configure_http(
        *(FakeResponse(status=302, headers={"Location": "/same-place"}) for _ in range(4))
    )
    with pytest.raises(ManagedArtifactError, match="redirect limit"):
        with stage_managed_artifact("ruff", ManagedTarget.macos_arm64, consent=True):
            pytest.fail("unexpected successful staging")
    assert len(requests) == 4


@pytest.mark.parametrize(
    ("consent", "offline", "message"),
    [(False, False, "Explicit approval"), (True, True, "Offline mode")],
)
def test_network_requires_online_mode_and_consent(
    consent: bool, offline: bool, message: str, configure_http: Callable
) -> None:
    requests = configure_http()
    with pytest.raises(ManagedArtifactError, match=message):
        with stage_managed_artifact(
            "ruff", ManagedTarget.macos_arm64, consent=consent, offline=offline
        ):
            pytest.fail("unexpected successful staging")
    assert not requests


@pytest.mark.parametrize(
    ("reply", "message"),
    [
        (TimeoutError(), "timed out"),
        (FakeResponse(status=404), "HTTP 404"),
        (FakeResponse(_PAYLOAD, headers={"Content-Length": "999"}), "does not match"),
        (FakeResponse(_PAYLOAD + b"x"), "exceeded its approved size"),
        (FakeResponse(b"!" * len(_PAYLOAD)), "SHA-256 verification"),
        (FakeResponse(b"short"), "SHA-256 verification"),
    ],
)
def test_failed_download_leaves_no_partial_files(
    reply: FakeResponse | BaseException,
    message: str,
    configure_http: Callable,
    configure_manifest: Callable,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    configure_manifest(_PAYLOAD)
    configure_http(reply)
    monkeypatch.setattr(managed_artifacts, "TemporaryDirectory", _temp_directory_in(tmp_path))
    previous = tmp_path / "previous"
    previous.write_bytes(_PAYLOAD)
    with pytest.raises(ManagedArtifactError, match=message):
        with stage_managed_artifact("ruff", ManagedTarget.macos_arm64, consent=True):
            pytest.fail("unexpected successful staging")
    assert list(tmp_path.iterdir()) == [previous]
    assert previous.read_bytes() == _PAYLOAD


def _temp_directory_in(root: Path) -> Callable:
    from tempfile import TemporaryDirectory

    def new_temp_directory(*, prefix: str) -> TemporaryDirectory:
        return TemporaryDirectory(dir=root, prefix=prefix)

    return new_temp_directory


def test_cancelled_read_cleans_partial_staging(
    configure_http: Callable,
    configure_manifest: Callable,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class CancelledResponse(FakeResponse):
        def read1(self, size: int = -1) -> bytes:
            if self.tell():
                raise KeyboardInterrupt
            return super().read1(1)

    configure_manifest(_PAYLOAD)
    configure_http(CancelledResponse(_PAYLOAD))
    monkeypatch.setattr(managed_artifacts, "TemporaryDirectory", _temp_directory_in(tmp_path))
    with pytest.raises(KeyboardInterrupt):
        with stage_managed_artifact("ruff", ManagedTarget.macos_arm64, consent=True):
            pytest.fail("unexpected successful staging")
    assert list(tmp_path.iterdir()) == []


def _zip_archive(*names: str, symlink: bool = False) -> bytes:
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, mode="w") as archive:
        for name in names:
            member = zipfile.ZipInfo(name)
            if symlink:
                member.external_attr = stat.S_IFLNK << 16
            archive.writestr(member, _PAYLOAD)
    return stream.getvalue()


def _tar_archive(*names: str, link_type: bytes | None = None) -> bytes:
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w:gz") as archive:
        for name in names:
            member = tarfile.TarInfo(name)
            if link_type:
                member.type = link_type
                member.linkname = "outside"
                archive.addfile(member)
            else:
                member.size = len(_PAYLOAD)
                archive.addfile(member, io.BytesIO(_PAYLOAD))
    return stream.getvalue()


@pytest.mark.parametrize(
    ("body", "artifact_format", "archive_name", "target", "expected"),
    [
        (
            _zip_archive("ruff.exe"),
            "zip",
            "ruff-fixture.zip",
            ManagedTarget.windows_x64,
            "ruff.exe",
        ),
        (
            _tar_archive("ruff-fixture/ruff"),
            "tar.gz",
            "ruff-fixture.tar.gz",
            ManagedTarget.macos_arm64,
            "ruff",
        ),
    ],
)
def test_only_expected_executable_is_staged(
    body: bytes,
    artifact_format: ArtifactFormat,
    archive_name: str,
    target: ManagedTarget,
    expected: str,
    configure_http: Callable,
    configure_manifest: Callable,
) -> None:
    configure_manifest(body, artifact_format, archive_name, target)
    configure_http(FakeResponse(body))
    with stage_managed_artifact("ruff", target, consent=True) as executable:
        assert executable.name == expected
        assert executable.read_bytes() == _PAYLOAD
    assert not executable.parent.exists()


@pytest.mark.parametrize(
    ("body", "artifact_format", "archive_name", "target"),
    [
        (_zip_archive("../ruff.exe"), "zip", "ruff-fixture.zip", ManagedTarget.windows_x64),
        (
            _zip_archive("ruff.exe", symlink=True),
            "zip",
            "ruff-fixture.zip",
            ManagedTarget.windows_x64,
        ),
        (
            _tar_archive("/ruff-fixture/ruff"),
            "tar.gz",
            "ruff-fixture.tar.gz",
            ManagedTarget.macos_arm64,
        ),
        (
            _tar_archive("ruff-fixture/ruff", link_type=tarfile.SYMTYPE),
            "tar.gz",
            "ruff-fixture.tar.gz",
            ManagedTarget.macos_arm64,
        ),
        (
            _tar_archive("ruff-fixture/ruff", link_type=tarfile.LNKTYPE),
            "tar.gz",
            "ruff-fixture.tar.gz",
            ManagedTarget.macos_arm64,
        ),
        (
            _tar_archive("ruff-fixture/ruff", "../unsafe"),
            "tar.gz",
            "ruff-fixture.tar.gz",
            ManagedTarget.macos_arm64,
        ),
    ],
)
def test_unsafe_members_fail_without_publishing_partial_extraction(
    body: bytes,
    artifact_format: ArtifactFormat,
    archive_name: str,
    target: ManagedTarget,
    configure_http: Callable,
    configure_manifest: Callable,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    configure_manifest(body, artifact_format, archive_name, target)
    configure_http(FakeResponse(body))
    monkeypatch.setattr(managed_artifacts, "TemporaryDirectory", _temp_directory_in(tmp_path))
    with pytest.raises(ManagedArtifactError, match="unsafe or unexpected"):
        with stage_managed_artifact("ruff", target, consent=True):
            pytest.fail("unexpected successful staging")
    assert list(tmp_path.iterdir()) == []


def test_gzip_expansion_limit_is_checked_before_processing_tar_entries(
    configure_http: Callable, configure_manifest: Callable, monkeypatch: pytest.MonkeyPatch
) -> None:
    body = _tar_archive("ruff-fixture/ruff")
    configure_manifest(body, "tar.gz", "ruff-fixture.tar.gz")
    configure_http(FakeResponse(body))
    monkeypatch.setattr(managed_artifacts, "_MAX_EXPANDED_BYTES", 64)
    with pytest.raises(ManagedArtifactError, match="expanded artifact exceeds"):
        with stage_managed_artifact("ruff", ManagedTarget.macos_arm64, consent=True):
            pytest.fail("unexpected successful staging")
