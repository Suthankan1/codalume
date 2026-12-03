from pathlib import Path
from unittest.mock import Mock

import pytest
from typer.testing import CliRunner

from codalume import cli, managed_setup
from codalume.managed_cache import ManagedTarget, locate_managed_cache

runner = CliRunner()


def test_biome_setup_requires_explicit_consent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path.resolve()
    workspace = root / "workspace"
    workspace.mkdir()
    cache = locate_managed_cache(target=ManagedTarget.macos_arm64, home=root, environ={})
    monkeypatch.setattr(managed_setup, "locate_managed_cache", lambda: cache)
    install = Mock(side_effect=AssertionError("unexpected acquisition"))
    monkeypatch.setattr(managed_setup, "install_managed_tool", install)

    result = runner.invoke(cli.app, ["setup", str(workspace), "--tool=biome"])

    assert result.exit_code == 2 and result.stdout == ""
    assert "88,233,152-byte" in result.stderr and "--yes" in result.stderr
    install.assert_not_called()


def test_unsupported_biome_platform_reports_missing_coverage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from codalume import managed_cache

    monkeypatch.setattr(managed_cache.platform, "machine", lambda: "riscv64")
    monkeypatch.setattr(managed_cache.sysconfig, "get_platform", lambda: "win-riscv64")
    install = Mock(side_effect=AssertionError("unexpected acquisition"))
    monkeypatch.setattr(managed_setup, "install_managed_tool", install)
    result = runner.invoke(cli.app, ["setup", str(tmp_path), "--tool=biome", "--yes"])
    assert result.exit_code == 2 and result.stdout == ""
    assert "locally installed tool" in result.stderr
    install.assert_not_called()


@pytest.mark.parametrize("command", ["check", "format"])
def test_managed_biome_requires_an_isolated_workspace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    unexpected = Mock(side_effect=AssertionError("tool resolved before isolation was checked"))
    monkeypatch.setattr(cli, "require_analysis_tool", unexpected)
    result = runner.invoke(cli.app, [command, str(tmp_path), "--managed", "--language=javascript"])
    assert result.exit_code == 2 and result.stdout == ""
    assert "requires --isolated" in result.stderr
    unexpected.assert_not_called()


def test_both_languages_select_the_same_biome_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cached = tmp_path.parent / "managed-biome"
    resolve = Mock(return_value=cached)
    report = Mock(return_value=([], "No findings."))
    analyze = Mock(return_value=[])
    monkeypatch.setattr(cli, "require_analysis_tool", resolve)
    monkeypatch.setattr(cli, "run_check", report)
    monkeypatch.setattr(cli, "lint_biome", analyze)
    (tmp_path / "module.js").write_bytes(b"export const count=1\n")
    (tmp_path / "module.ts").write_bytes(b"export const count:number=1\n")
    for language in ("javascript", "typescript"):
        args = [str(tmp_path), "--managed", "--language", language]
        result = runner.invoke(cli.app, ["check", *args, "--isolated", "--lint"])
        assert result.exit_code == 0, result.output
        assert report.call_args.kwargs["executable_path"] == cached
        result = runner.invoke(cli.app, ["readability", *args, "--max-complexity=1"])
        assert result.exit_code == 0, result.output
        assert analyze.call_args.kwargs["executable_path"] == cached
    assert [call.args[0] for call in resolve.call_args_list] == ["biome"] * 4
