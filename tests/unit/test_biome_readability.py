import json
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from codalume import biome
from codalume.cli import app
from codalume.discovery import executable

runner = CliRunner()
requires_biome = pytest.mark.skipif(executable("biome") is None, reason="Biome is unavailable")


def _args(root: Path, language: str = "javascript") -> list[str]:
    return ["readability", str(root), f"--language={language}", "--format=json"]


@requires_biome
@pytest.mark.parametrize(
    ("language", "extension", "parameter", "value"),
    [
        ("javascript", "js", "x", "x"),
        ("javascript", "jsx", "x", "<span />"),
        ("typescript", "ts", "x: number", "x"),
        ("typescript", "tsx", "x: number", "<span />"),
    ],
)
def test_complexity_is_opt_in_and_uses_isolated_snapshots(
    tmp_path: Path, language: str, extension: str, parameter: str, value: str
) -> None:
    source = tmp_path / f"example.{extension}"
    original = (
        f'const emoji = "🚀";\tfunction détour({parameter}) {{\n'
        "  if (x) {\n"
        f"    if (x > 1) return {value};\n"
        "  }\n"
        "}\n"
    ).encode()
    source.write_bytes(original)
    (tmp_path / "biome.json").write_bytes(b"{invalid")
    result = runner.invoke(app, [*_args(tmp_path, language), "--max-complexity=2"])

    assert result.exit_code == 1, result.stderr
    report = json.loads(result.stdout)
    assert report["schema_version"] == 1
    [finding] = report["diagnostics"]
    assert finding["code"] == "lint/complexity/noExcessiveCognitiveComplexity"
    assert (finding["path"], finding["line"], finding["column"], finding["end_column"]) == (
        source.name,
        1,
        29,
        35,
    )
    assert finding["message"] == "Excessive complexity of 3 detected (max: 2)."

    at_limit = runner.invoke(app, [*_args(tmp_path, language), "--max-complexity=3"])
    assert at_limit.exit_code == 0, at_limit.stderr
    assert json.loads(at_limit.stdout)["diagnostics"] == []
    assert source.read_bytes() == original


@requires_biome
def test_malformed_source_returns_a_parse_finding(tmp_path: Path) -> None:
    (tmp_path / "broken.tsx").write_bytes(b"export const element = <span")
    result = runner.invoke(app, [*_args(tmp_path, "typescript"), "--max-complexity=2"])
    assert result.exit_code == 1, result.stderr
    assert {row["code"] for row in json.loads(result.stdout)["diagnostics"]} == {"BIOME000"}


@pytest.mark.parametrize("version", [None, b"Version: 2.6.10\n"])
def test_complexity_requires_a_matching_tool_only_for_nonempty_scopes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, version: bytes | None
) -> None:
    monkeypatch.setattr(biome, "executable", lambda _: "biome" if version else None)
    monkeypatch.setattr(
        biome,
        "run_tool",
        lambda command, **kwargs: subprocess.CompletedProcess(command, 0, version),
    )
    args = [*_args(tmp_path), "--max-complexity=2"]
    empty = runner.invoke(app, args)
    assert empty.exit_code == 0
    assert json.loads(empty.stdout)["diagnostics"] == []
    (tmp_path / "input.js").write_bytes(b"export const v = 1;\n")

    result = runner.invoke(app, args)
    assert result.exit_code == 2
    assert result.stdout == ""
    assert "2.6.9" in result.stderr


@pytest.mark.parametrize(
    ("language", "options", "message"),
    [
        ("javascript", [], "require --max-complexity"),
        ("typescript", ["--max-complexity=2", "--max-nesting=1"], "support --max-complexity"),
        ("python", ["--max-complexity=2"], "requires --language javascript or typescript"),
        ("javascript", ["--max-complexity=255"], "Invalid value"),
    ],
)
def test_complexity_option_validation(
    tmp_path: Path, language: str, options: list[str], message: str
) -> None:
    result = runner.invoke(app, [*_args(tmp_path / "missing", language), *options])
    assert result.exit_code == 2
    assert result.stdout == ""
    assert message in result.stderr
