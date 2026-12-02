import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from codalume import diagnostics, ruff_adapter
from codalume.cli import app
from codalume.source_io import MAX_SOURCE_BYTES, SourceError, read_source

runner = CliRunner()


def put(root: Path, name: str, content: str) -> Path:
    file = root / name
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(content.encode("utf-8"))
    return file


def test_json_findings_are_relative_sorted_and_read_only(tmp_path, monkeypatch) -> None:
    put(tmp_path, "ruff.toml", 'fix = true\nfix-only = true\nexclude = ["skip.py"]\n')
    first = put(tmp_path, "a/first.py", "import os\n")
    last = put(tmp_path, "z.py", "import sys\n")
    put(tmp_path, "skip.py", "import pathlib\n")
    outside = tmp_path.parent / f"{tmp_path.name}-ruff-output"
    monkeypatch.setenv("RUFF_OUTPUT_FILE", str(outside))
    monkeypatch.setenv("RUFF_CACHE_DIR", str(tmp_path / "user-cache"))

    result = runner.invoke(app, ["check", str(tmp_path), "--format", "json"])
    assert result.exit_code == 1
    assert result.stderr == ""
    report = json.loads(result.stdout)
    assert report["schema_version"] == 1
    assert [item["path"] for item in report["diagnostics"]] == ["a/first.py", "z.py"]
    assert report["diagnostics"][0] == {
        "path": "a/first.py",
        "line": 1,
        "column": 8,
        "end_line": 1,
        "end_column": 10,
        "code": "F401",
        "message": "`os` imported but unused",
        "severity": "error",
    }
    assert first.read_bytes() == b"import os\n"
    assert last.read_bytes() == b"import sys\n"
    assert not outside.exists()
    assert not (tmp_path / "user-cache").exists()
    assert not (tmp_path / ".ruff_cache").exists()


def test_check_uses_nested_configuration(tmp_path: Path) -> None:
    put(tmp_path, "ruff.toml", '[lint]\nselect = ["F"]\n')
    put(tmp_path, "inner/ruff.toml", '[lint]\nignore = ["F401"]\n')
    put(tmp_path, "inner/file.py", "import os\n")
    result = runner.invoke(app, ["check", str(tmp_path), "--format=json"])
    assert result.exit_code == 0
    assert json.loads(result.stdout) == {"schema_version": 1, "diagnostics": []}


def test_ruff_inherited_settings_depend_on_configuration_mode(tmp_path: Path) -> None:
    put(tmp_path, "shared.toml", 'lint.ignore = ["F401"]\n')
    put(tmp_path, "project/ruff.toml", 'extend = "../shared.toml"\n')
    source = put(tmp_path, "project/program.py", "import os\n")
    args = ["check", str(source.parent), "--format=json"]
    native = runner.invoke(app, args)
    isolated = runner.invoke(app, [*args, "--isolated"])
    assert native.exit_code == 0
    assert json.loads(native.stdout)["diagnostics"] == []
    assert isolated.exit_code == 1
    assert [d["code"] for d in json.loads(isolated.stdout)["diagnostics"]] == ["F401"]


def test_check_reports_invalid_config_without_json_stdout(tmp_path: Path) -> None:
    put(tmp_path, "ruff.toml", "invalid = [")
    put(tmp_path, "file.py", "import os\n")
    result = runner.invoke(app, ["check", str(tmp_path), "--format=json"])
    assert result.exit_code == 2
    assert result.stdout == ""
    assert "Ruff failed" in result.stderr


def test_isolated_check_uses_ruff_defaults_with_invalid_project_config(tmp_path: Path) -> None:
    put(tmp_path, "ruff.toml", "invalid = [")
    source = put(tmp_path, "file.py", "import os\n")

    result = runner.invoke(app, ["check", str(tmp_path), "--isolated", "--format=json"])

    assert result.exit_code == 1
    assert result.stderr == ""
    assert [item["code"] for item in json.loads(result.stdout)["diagnostics"]] == ["F401"]
    assert source.read_bytes() == b"import os\n"


def test_check_reports_missing_ruff(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(ruff_adapter, "executable", lambda _: None)
    result = runner.invoke(app, ["check", str(tmp_path)])
    assert result.exit_code == 2
    assert result.stdout == ""
    assert "Ruff is required" in result.stderr


@pytest.mark.parametrize("command", ["check", "readability"])
def test_reports_over_the_limit_fail_without_partial_json(tmp_path: Path, monkeypatch, command):
    monkeypatch.setattr(diagnostics, "_MAX_DIAGNOSTICS", 1)
    if command == "check":
        content = "import os\n"
        options = ["--isolated"]
    else:
        content = "def sample():\n    return 1\n"
        options = ["--max-function-lines=1"]
    put(tmp_path, "a.py", content)
    put(tmp_path, "b.py", content)

    result = runner.invoke(app, [command, str(tmp_path), "--format=json", *options])

    assert result.exit_code == 2
    assert result.stdout == ""
    assert "report exceeds the collection limit" in result.stderr


def test_report_text_budget_counts_encoded_bytes(monkeypatch) -> None:
    finding = diagnostics.Diagnostic("é.py", 1, 1, 1, 2, "F401", "é", "error")
    monkeypatch.setattr(diagnostics, "_MAX_DIAGNOSTIC_TEXT_BYTES", 16)

    assert diagnostics.sorted_diagnostics(iter([finding])) == [finding]
    monkeypatch.setattr(diagnostics, "_MAX_DIAGNOSTIC_TEXT_BYTES", 15)
    with pytest.raises(diagnostics.DiagnosticLimitError):
        diagnostics.sorted_diagnostics(iter([finding]))


def test_analysis_refuses_oversized_source_but_scan_lists_it(tmp_path: Path) -> None:
    file = tmp_path / "large.py"
    with file.open("wb") as stream:
        stream.truncate(MAX_SOURCE_BYTES + 1)

    scan = runner.invoke(app, ["scan", str(tmp_path)])
    assert scan.exit_code == 0
    assert scan.stdout == "python\tlarge.py\n"

    check = runner.invoke(app, ["check", str(tmp_path), "--format", "json"])
    assert check.exit_code == 2
    assert check.stdout == ""
    assert "large.py" in check.stderr
    assert "8 MiB limit" in check.stderr


def test_source_rejects_replaced_links_and_escape(tmp_path: Path) -> None:
    root = tmp_path / "workspace"
    root.mkdir()
    outside = put(tmp_path, "outside/data.py", "private = True\n")
    try:
        (root / "linked.py").symlink_to(outside)
        (root / "parent").symlink_to(outside.parent, target_is_directory=True)
    except (NotImplementedError, OSError):
        pytest.skip("symbolic links are unavailable")
    for name in ("linked.py", "parent/data.py", "../outside/data.py"):
        with pytest.raises(SourceError):
            read_source(root.resolve(), Path(name))
