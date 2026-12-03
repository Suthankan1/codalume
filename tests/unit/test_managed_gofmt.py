import io
import os
import subprocess
import tarfile
import zipfile
from pathlib import Path

import pytest
from typer.testing import CliRunner

from codalume import managed_resolution
from codalume.cli import app
from codalume.managed_artifacts import ManagedArtifactError, _go_sdk_tar, _go_sdk_zip
from codalume.managed_resolution import resolve_managed_tool

_PAYLOAD = b"verified gofmt fixture"


@pytest.mark.parametrize("archive_format", ["tar", "zip"])
def test_sdk_extracts_only_the_formatter(tmp_path: Path, archive_format: str) -> None:
    archive = tmp_path / f"sdk.{archive_format}"
    if archive_format == "zip":
        with zipfile.ZipFile(archive, "w") as packed:
            packed.writestr("go/bin/gofmt.exe", _PAYLOAD)
            packed.writestr("go/bin/go.exe", b"uninstalled compiler")
        extract = _go_sdk_zip
    else:
        with tarfile.open(archive, "w:gz") as packed:
            for name in ("go/bin/gofmt", "go/bin/go"):
                entry = tarfile.TarInfo(name)
                entry.size = len(_PAYLOAD)
                packed.addfile(entry, io.BytesIO(_PAYLOAD))
        extract = _go_sdk_tar
    executable = tmp_path / "selected"
    extract(archive, executable)
    assert executable.read_bytes() == _PAYLOAD
    assert not (tmp_path / "go").exists()


def test_go_sdk_rejects_unsafe_extra_zip_entry(tmp_path: Path) -> None:
    archive = tmp_path / "sdk.zip"
    with zipfile.ZipFile(archive, "w") as packed:
        packed.writestr("go/bin/gofmt.exe", _PAYLOAD)
        packed.writestr("go/../outside", _PAYLOAD)
    selected = tmp_path / "selected"
    with pytest.raises(ManagedArtifactError, match="unsafe entry"):
        _go_sdk_zip(archive, selected)
    assert not selected.exists()


@pytest.mark.parametrize("version", ["1.26.0", "1.25.0"])
def test_local_formatter_version_is_probed_by_its_trusted_sibling(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, version: str
) -> None:
    root = tmp_path.resolve()
    workspace = root / "workspace"
    workspace.mkdir()
    suffix = ".exe" if os.name == "nt" else ""
    go = root / f"go{suffix}"
    formatter = root / f"gofmt{suffix}"
    for binary in (go, formatter):
        binary.write_bytes(_PAYLOAD)
        binary.chmod(0o700)
    monkeypatch.setenv("PATH", str(root))
    monkeypatch.setenv("GOENV", "preserve-real-environment")

    def probe(command, *, cwd, env, timeout):
        assert command == [str(go), "version", str(formatter)]
        assert not cwd.is_relative_to(workspace)
        assert env["GOENV"] == "off" and env["GOTOOLCHAIN"] == "local" and env["GOPROXY"] == "off"
        output = os.fsencode(formatter) + f": go{version}\n".encode()
        return subprocess.CompletedProcess(command, 0, output, b"")

    monkeypatch.setattr(managed_resolution, "run_tool", probe)
    selected = resolve_managed_tool("gofmt", workspace, override=formatter)
    if version == "1.26.0":
        assert selected.executable == formatter
        assert selected.version == version
    else:
        assert selected.executable is None and "requires 1.26.0" in selected.reason
    assert os.environ["GOENV"] == "preserve-real-environment"


def test_offline_plan_reports_missing_go_formatter(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    monkeypatch.setenv("PATH", str(tmp_path / "empty-bin"))
    from codalume import managed_setup
    from codalume.managed_cache import ManagedTarget, locate_managed_cache

    cache = locate_managed_cache(
        target=ManagedTarget.macos_arm64, home=tmp_path.resolve(), environ={}
    )
    monkeypatch.setattr(managed_setup, "locate_managed_cache", lambda: cache)
    result = CliRunner().invoke(app, ["setup", str(workspace), "--tool=gofmt", "--offline"])
    assert result.exit_code == 2 and result.stdout == ""
    assert "Offline setup" in result.stderr
    assert not cache.directory.exists()
