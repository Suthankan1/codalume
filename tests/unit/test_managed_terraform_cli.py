import json
import os
import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest
from typer.testing import CliRunner

from codalume import managed_resolution, managed_setup
from codalume.cli import app

runner = CliRunner()


@pytest.fixture
def existing_terraform(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    root = tmp_path.resolve()
    workspace = root / "workspace"
    workspace.mkdir()
    bin_dir = root / "tools"
    bin_dir.mkdir()
    binary = bin_dir / ("terraform.exe" if os.name == "nt" else "terraform")
    binary.write_bytes(b"test executable")
    binary.chmod(0o700)
    monkeypatch.setenv("PATH", str(bin_dir))
    return workspace, binary


@pytest.mark.parametrize("version", ["1.16.3", "1.16.2"])
def test_local_terraform_only_probes_version_even_with_setup_consent(
    existing_terraform: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, version: str
) -> None:
    workspace, binary = existing_terraform

    def probe(command, *, cwd, env, timeout):
        assert command == [str(binary), "version", "-json"]
        assert env["CHECKPOINT_DISABLE"] == "1"
        assert env["TF_CLI_CONFIG_FILE"] == os.devnull
        assert not cwd.is_relative_to(workspace)
        output = json.dumps({"terraform_version": version, "provider_selections": {}}).encode()
        return subprocess.CompletedProcess(command, 0, output, b"")

    monkeypatch.setattr(managed_resolution, "run_tool", probe)
    install = Mock(side_effect=AssertionError("Terraform download is deferred"))
    monkeypatch.setattr(managed_setup, "install_managed_tool", install)
    result = runner.invoke(app, ["setup", str(workspace), "--tool=terraform", "--yes", "--offline"])
    if version == "1.16.3":
        assert result.exit_code == 0
        assert result.stdout == "terraform 1.16.3 ready.\n"
    else:
        assert result.exit_code == 2 and result.stdout == ""
        assert "requires 1.16.3" in result.stderr
        assert "deferred" in result.stderr
    assert list(workspace.iterdir()) == []
    install.assert_not_called()
    structured = runner.invoke(
        app, ["setup", str(workspace), "--tool=terraform", "--offline", "--format=json-v1"]
    )
    assert structured.exit_code == result.exit_code and structured.stderr == ""
    (coverage,) = json.loads(structured.stdout)["result"]["coverage"]
    assert coverage["state"] == ("ready" if version == "1.16.3" else "unsupported")


def test_missing_terraform_deferred_distribution_is_actionable(
    existing_terraform: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace, binary = existing_terraform
    binary.unlink()
    (workspace / "main.tf").write_bytes(b'x="value"\n')
    resolve = Mock(side_effect=AssertionError("No Terraform executable exists"))
    monkeypatch.setattr(managed_resolution, "run_tool", resolve)
    result = runner.invoke(
        app, ["check", str(workspace), "--language=terraform", "--managed", "--format=json-v2"]
    )
    assert result.exit_code == 2 and result.stdout == ""
    assert "deferred pending review" in result.stderr
    resolve.assert_not_called()
