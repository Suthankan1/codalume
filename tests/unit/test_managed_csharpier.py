import json
import os
import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest
from typer.testing import CliRunner

from codalume import external_formatter, managed_resolution, managed_setup
from codalume.cli import app


@pytest.fixture
def local_csharpier(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    workspace = tmp_path.resolve() / "workspace"
    workspace.mkdir()
    bin_dir = workspace.parent / "local-tools"
    bin_dir.mkdir()
    apphost = bin_dir / ("csharpier.exe" if os.name == "nt" else "csharpier")
    apphost.write_bytes(b"test executable")
    apphost.chmod(0o700)
    monkeypatch.setenv("PATH", str(bin_dir))
    monkeypatch.setenv("DOTNET_ROOT", str(workspace))
    monkeypatch.setenv("DOTNET_STARTUP_HOOKS", str(workspace / "hook.dll"))
    installer = Mock(side_effect=AssertionError("unexpected download"))
    monkeypatch.setattr(managed_setup, "install_managed_tool", installer)
    return workspace, apphost


def test_project_setup_and_offline_checks_reuse_local_apphost(
    local_csharpier: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace, apphost = local_csharpier
    sources = {"Example.cs": b"class Example{}\n", "sample script.csx": b"int x=1;\n"}
    for name, content in sources.items():
        (workspace / name).write_bytes(content)

    def probe(command, *, cwd, env, timeout):
        assert command == [str(apphost), "--version"] and not cwd.is_relative_to(workspace)
        assert "DOTNET_ROOT" not in env and "DOTNET_STARTUP_HOOKS" not in env
        assert env["DOTNET_CLI_TELEMETRY_OPTOUT"] == "1"
        return subprocess.CompletedProcess(command, 0, b"1.4.2\n", b"")

    def format_source(command, *, cwd, env, content):
        assert command[0] == str(apphost) and cwd == workspace
        assert "DOTNET_ROOT" not in env and "DOTNET_STARTUP_HOOKS" not in env
        return subprocess.CompletedProcess(command, 0, content.replace(b"=", b" = ") + b"\n", b"")

    version = Mock(side_effect=probe)
    monkeypatch.setattr(managed_resolution, "run_tool", version)
    monkeypatch.setattr(external_formatter, "run_tool", format_source)
    runner = CliRunner()
    status = runner.invoke(app, ["status", str(workspace), "--format=json-v1"])
    assert status.exit_code == 2 and "--tool csharpier" in status.stdout
    version.assert_not_called()
    setup = runner.invoke(app, ["setup", str(workspace), "--offline", "--format=json-v1"])
    assert setup.exit_code == 0 and "Verified local version 1.4.2" in setup.stdout
    assert not json.loads(setup.stdout)["extensions"]["downloads"]
    check = runner.invoke(
        app, ["check", str(workspace), "--managed", "--language=csharp", "--format=json-v2"]
    )
    assert check.exit_code == 1 and check.stderr == ""
    assert [item["path"] for item in json.loads(check.stdout)["diagnostics"]] == list(sources)
    assert {path.name: path.read_bytes() for path in workspace.iterdir()} == sources


@pytest.mark.parametrize(
    ("status", "stdout", "expected"),
    [
        (0, b"1.4.1\n", "Managed mode requires 1.4.2"),
        (1, b"", "registered .NET runtime matches"),
    ],
)
def test_csharpier_probe_explains_version_and_runtime_failures(
    local_csharpier: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    status: int,
    stdout: bytes,
    expected: str,
) -> None:
    workspace, apphost = local_csharpier
    monkeypatch.setattr(
        managed_resolution,
        "run_tool",
        lambda *_args, **_kwargs: subprocess.CompletedProcess([apphost], status, stdout, b""),
    )
    result = CliRunner().invoke(app, ["setup", str(workspace), "--tool=csharpier", "--offline"])
    assert result.exit_code == 2 and result.stdout == ""
    assert expected in result.stderr
    assert str(workspace) not in result.stderr
