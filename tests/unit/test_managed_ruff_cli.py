import os
from pathlib import Path
from unittest.mock import Mock

import pytest
from typer.testing import CliRunner

from codalume import managed_setup
from codalume.cli import app
from codalume.managed_cache import ManagedTarget, locate_managed_cache
from codalume.managed_resolution import ToolResolution, trusted_git

runner = CliRunner()


@pytest.fixture
def isolated_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    cache = locate_managed_cache(
        target=ManagedTarget.macos_arm64, home=tmp_path.resolve(), environ={}
    )
    monkeypatch.setattr(managed_setup, "locate_managed_cache", lambda: cache)
    return workspace


def test_setup_requires_approval_and_offline_does_not_install(
    isolated_workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install = Mock(side_effect=AssertionError("unexpected download"))
    monkeypatch.setattr(managed_setup, "install_managed_tool", install)
    args = ["setup", str(isolated_workspace), "--tool=ruff"]
    missing = runner.invoke(app, args)
    assert missing.exit_code == 2
    assert missing.stdout == ""
    assert "9,496,139-byte" in missing.stderr and "--yes" in missing.stderr
    offline = runner.invoke(app, [*args, "--offline", "--yes"])
    assert offline.exit_code == 2 and "Offline setup" in offline.stderr
    assert offline.stdout == ""
    install.assert_not_called()


def test_setup_with_consent_verifies_new_installation_and_offline_reuses_it(
    isolated_workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    binary = isolated_workspace.parent / "cached-ruff"
    ready = ToolResolution(binary, "managed", "0.17.6", "ready")
    missing = ToolResolution(None, None, None, "Ruff is missing.")
    resolver = Mock(side_effect=[missing, ready, ready])
    install = Mock()
    monkeypatch.setattr(managed_setup, "resolve_managed_tool", resolver)
    monkeypatch.setattr(managed_setup, "install_managed_tool", install)
    args = ["setup", str(isolated_workspace), "--tool=ruff"]
    first = runner.invoke(app, [*args, "--yes"])
    assert first.exit_code == 0 and first.stdout == "ruff 0.17.6 ready.\n"
    second = runner.invoke(app, [*args, "--offline"])
    assert second.exit_code == 0 and second.stdout == first.stdout
    assert install.call_count == 1 and install.call_args.kwargs == {"consent": True}
    assert all(call.kwargs["pinned_only"] for call in resolver.call_args_list)


@pytest.mark.parametrize("command", ["check", "format", "fix"])
def test_managed_operations_never_report_success_when_tool_is_missing(
    isolated_workspace: Path, monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    source = isolated_workspace / "sample.py"
    source.write_bytes(b"import os\n")
    install = Mock(side_effect=AssertionError("unexpected download"))
    monkeypatch.setattr(managed_setup, "install_managed_tool", install)
    args = [command, str(isolated_workspace), "--managed", "--isolated"]
    if command == "check":
        args.append("--format=json-v2")
    else:
        args.append("--diff")
    result = runner.invoke(app, args)
    assert result.exit_code == 2
    assert result.stdout == ""
    assert "Verified ruff 0.17.6 is missing" in result.stderr
    assert source.read_bytes() == b"import os\n"
    install.assert_not_called()


def test_setup_rejects_workspace_cache_before_install(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path.resolve()
    cache = locate_managed_cache(target=ManagedTarget.macos_arm64, home=workspace, environ={})
    monkeypatch.setattr(managed_setup, "locate_managed_cache", lambda: cache)
    result = runner.invoke(app, ["setup", str(workspace), "--tool=ruff", "--yes"])
    assert result.exit_code == 2 and "outside the workspace" in result.stderr
    assert not cache.directory.exists()


def test_managed_discovery_rejects_git_from_the_workspace(
    isolated_workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = isolated_workspace.resolve()
    setup_tools = workspace.parent / "trusted-bin"
    setup_tools.mkdir()
    filename = "git.exe" if os.name == "nt" else "git"
    for directory in (workspace, setup_tools):
        binary = directory / filename
        binary.write_bytes(b"tool fixture")
        binary.chmod(0o700)
    monkeypatch.setenv("PATH", os.pathsep.join((str(workspace), str(setup_tools))))
    assert trusted_git(workspace) == str(setup_tools / filename)
