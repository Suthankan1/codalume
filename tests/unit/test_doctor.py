import json
import os
from pathlib import Path

from pytest import MonkeyPatch, mark
from typer.testing import CliRunner

from codalume import cli

runner = CliRunner()


@mark.parametrize("write_supported", [True, False])
def test_doctor_reports_tools_and_platform_support(
    tmp_path: Path, monkeypatch: MonkeyPatch, write_supported: bool
) -> None:
    name = "biome.exe" if os.name == "nt" else "biome"
    tool = tmp_path / name
    tool.write_bytes(b"invalid executable")
    tool.chmod(0o700)
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setattr(cli, "supports_write", lambda: write_supported)

    def unexpected_discovery(path: Path) -> None:
        raise AssertionError(f"Doctor tried to inspect {path}")

    monkeypatch.setattr(cli, "discover", unexpected_discovery)
    result = runner.invoke(cli.app, ["doctor"])

    assert result.exit_code == 0
    assert result.stderr == ""
    assert (
        "Guarded writes (--write): "
        + ("supported" if write_supported else "unavailable on this platform")
        in result.stdout
    )
    assert "versions and compatibility are unverified" in result.stdout
    assert "biome: found" in result.stdout
    assert "ruff: missing" in result.stdout
    assert "codalume-go-readability: missing (optional Go readability helper)" in result.stdout
    assert "Install the tools you need and add them to PATH" in result.stdout
    assert "#review-go-parameter-counts" in result.stdout
    assert "git: missing" in result.stdout
    assert "Install Git and add it to PATH to scan Git working trees" in result.stdout
    assert str(tmp_path) not in result.stdout


@mark.parametrize("report_format", ["text", "json"])
def test_doctor_reports_path_errors_without_emitting_a_partial_report(
    monkeypatch: MonkeyPatch, report_format: str
) -> None:
    def fail_lookup() -> dict[str, bool]:
        raise OSError("sensitive absolute path")

    monkeypatch.setattr(cli, "tool_availability", fail_lookup)
    result = runner.invoke(cli.app, ["doctor", "--format", report_format])

    assert result.exit_code == 2
    assert result.stdout == ""
    assert result.stderr == "codalume: Could not inspect PATH for native tools.\n"


def test_doctor_json_matches_documented_schema(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    for name in ("biome", "codalume-go-readability", "git"):
        tool = tmp_path / (f"{name}.exe" if os.name == "nt" else name)
        tool.write_bytes(b"invalid executable")
        tool.chmod(0o700)
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setattr(cli, "supports_write", lambda: False)
    result = runner.invoke(cli.app, ["doctor", "--format", "json"])

    assert result.exit_code == 0
    assert result.stderr == ""
    fixture = Path(__file__).resolve().parents[2] / "docs" / "examples" / "doctor-v1.json"
    assert json.loads(result.stdout) == json.loads(fixture.read_text(encoding="utf-8"))
    assert str(tmp_path) not in result.stdout

    monkeypatch.setenv("PATH", "")
    monkeypatch.setattr(cli, "supports_write", lambda: True)
    absent = runner.invoke(cli.app, ["doctor", "--format", "json"])
    assert absent.exit_code == 0
    assert absent.stderr == ""
    report = json.loads(absent.stdout)
    assert report["platform"]["guarded_writes"] is True
    assert all(tool["available"] is False for tool in report["tools"])


def test_missing_git_is_informational_for_doctor_and_required_for_worktrees(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", "")
    report = runner.invoke(cli.app, ["doctor", "--format=json"])
    assert report.exit_code == 0
    tools = json.loads(report.stdout)["tools"]
    [git] = [tool for tool in tools if tool["name"] == "git"]
    assert git == {"name": "git", "available": False, "optional_helper": False}

    scan = ["scan", str(tmp_path)]
    assert runner.invoke(cli.app, scan).exit_code == 0
    (tmp_path / ".git").mkdir()
    working_tree = runner.invoke(cli.app, scan)
    assert working_tree.exit_code == 2
    assert working_tree.stdout == ""
    assert "Git is required to scan a Git working tree" in working_tree.stderr
