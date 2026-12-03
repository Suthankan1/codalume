import os
import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest
from typer.testing import CliRunner

from codalume import managed_resolution, managed_setup
from codalume.cli import app
from codalume.managed_cache import ManagedTarget, locate_managed_cache
from codalume.managed_resolution import resolve_managed_tool

runner = CliRunner()


def test_java_setup_lists_native_size_and_defers_missing_platform(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path.resolve()
    workspace = root / "workspace"
    workspace.mkdir()
    install = Mock(side_effect=AssertionError("unexpected acquisition"))
    monkeypatch.setattr(managed_setup, "install_managed_tool", install)
    args = ["setup", str(workspace), "--tool=google-java-format"]
    cache = locate_managed_cache(target=ManagedTarget.macos_arm64, home=root, environ={})
    monkeypatch.setattr(managed_setup, "locate_managed_cache", lambda: cache)
    prompt = runner.invoke(app, args)
    assert prompt.exit_code == 2 and "31,549,264-byte" in prompt.stderr
    assert "--yes" in prompt.stderr

    unsupported = locate_managed_cache(target=ManagedTarget.windows_arm64, home=root, environ={})
    monkeypatch.setattr(managed_setup, "locate_managed_cache", lambda: unsupported)
    result = runner.invoke(app, [*args, "--yes"])
    assert result.exit_code == 2 and "no approved native asset" in result.stderr
    assert result.stdout == ""
    install.assert_not_called()


@pytest.mark.parametrize("version", ["2.0.0", "1.33.0"])
def test_java_version_probe_uses_stderr_without_jdk_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, version: str
) -> None:
    root = tmp_path.resolve()
    workspace = root / "workspace"
    workspace.mkdir()
    suffix = ".exe" if os.name == "nt" else ""
    binary = root / f"google-java-format{suffix}"
    binary.write_bytes(b"executable fixture")
    binary.chmod(0o700)
    monkeypatch.setenv("JAVA_HOME", "unchanged-test-value")

    def run(command, *, cwd, env, timeout):
        assert command == [str(binary), "--version"]
        assert "JAVA_HOME" not in env
        return subprocess.CompletedProcess(
            command, 0, b"", f"google-java-format: Version {version}\n".encode()
        )

    monkeypatch.setattr(managed_resolution, "run_tool", run)
    selected = resolve_managed_tool("google-java-format", workspace, override=binary)
    if version == "2.0.0":
        assert (selected.executable, selected.version) == (binary, version)
    else:
        assert selected.executable is None and "requires 2.0.0" in selected.reason
    assert os.environ["JAVA_HOME"] == "unchanged-test-value"
