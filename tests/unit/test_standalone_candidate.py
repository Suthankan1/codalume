import importlib
import json
import stat
import zipfile
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock

import pytest

_REVISION = "a" * 40


@pytest.fixture
def candidate(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]))
    return importlib.import_module("scripts.build_standalone_candidate")


def test_archive_binds_source_identity_sizes_and_file_contents(
    tmp_path: Path, candidate: ModuleType
) -> None:
    root = tmp_path / "bundle"
    root.mkdir()
    (root / candidate._LAUNCHER).write_bytes(b"launcher fixture")
    (root / "LICENSE-Codalume.txt").write_bytes(b"Apache-2.0")
    (root / "LICENSE-CPython.txt").write_bytes(b"PSF")
    archive = tmp_path / "candidate.zip"
    dependencies = [{"name": "fixture", "version": "1.0", "license": "MIT", "notices": []}]
    sidecar = candidate.package_bundle(root, archive, _REVISION, dependencies)

    launcher = candidate.verify_bundle(archive, sidecar, tmp_path / "extracted", _REVISION)
    assert launcher.read_bytes() == b"launcher fixture"
    with zipfile.ZipFile(archive) as bundle:
        metadata = json.loads(bundle.read(candidate._METADATA))
    assert metadata["source_revision"] == _REVISION and metadata["dependencies"] == dependencies
    with pytest.raises(RuntimeError, match="identity"):
        candidate.verify_bundle(archive, sidecar, tmp_path / "wrong-source", "b" * 40)
    archive.write_bytes(archive.read_bytes() + b"tampered")
    with pytest.raises(RuntimeError, match="SHA-256"):
        candidate.verify_bundle(archive, sidecar, tmp_path / "wrong-digest", _REVISION)


@pytest.mark.parametrize("name", ["../outside.txt", "nested/NUL.txt", "Windows:alternate"])
def test_verifier_rejects_unsafe_archive_members_before_extraction(
    tmp_path: Path, name: str, candidate: ModuleType
) -> None:
    archive = tmp_path / "unsafe.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        entry = zipfile.ZipInfo(name)
        entry.external_attr = (stat.S_IFREG | 0o644) << 16
        bundle.writestr(entry, b"unsafe fixture")
    sidecar = archive.with_suffix(".sha256")
    sidecar.write_text(f"{candidate.digest(archive)}  {archive.name}\n", encoding="ascii")
    output = tmp_path / "output"
    with pytest.raises(RuntimeError, match="unsafe"):
        candidate.verify_bundle(archive, sidecar, output, _REVISION)
    assert not output.exists() and not (tmp_path / "outside.txt").exists()


def test_ad_hoc_signing_fails_the_promotion_gate(
    tmp_path: Path, candidate: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    command = Mock(side_effect=[None, SimpleNamespace(stderr=b"Signature=adhoc\n")])
    monkeypatch.setattr(candidate, "sys", SimpleNamespace(platform="darwin"))
    monkeypatch.setattr(candidate, "subprocess", SimpleNamespace(run=command))
    with pytest.raises(RuntimeError, match="Developer ID Application"):
        candidate._verify_signing(tmp_path / candidate._LAUNCHER)
    assert command.call_count == 2
