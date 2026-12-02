import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from codalume import external_formatter, source_edit
from codalume.cli import app
from codalume.discovery import executable
from codalume.source_edit import supports_write

runner = CliRunner()
requires_gofmt = pytest.mark.skipif(executable("gofmt") is None, reason="gofmt is unavailable")


def test_scan_detects_go_and_python_in_sorted_path_order(tmp_path: Path) -> None:
    (tmp_path / "a.go").write_bytes(b"package main\n")
    (tmp_path / "b.py").write_bytes(b"a=1\n")
    (tmp_path / "vendor").mkdir()
    (tmp_path / "vendor" / "vendored.go").write_bytes(b"package vendor\n")
    result = runner.invoke(app, ["scan", str(tmp_path)])
    assert result.exit_code == 0
    assert result.stdout == "go\ta.go\npython\tb.py\n"


@requires_gofmt
def test_gofmt_check_diff_and_python_default_stay_separate(tmp_path: Path) -> None:
    before = b'package main\nfunc main(){println("hello")}\n'
    source = tmp_path / "a.go"
    source.write_bytes(before)
    (tmp_path / "b.py").write_bytes(b"a=1\n")

    check = runner.invoke(app, ["format", str(tmp_path)])
    assert check.exit_code == 1
    assert check.stdout == "Would change b.py\n"

    go_command = ["format", str(tmp_path), "--language", "go"]
    check = runner.invoke(app, go_command)
    assert check.exit_code == 1
    assert check.stdout == "Would change a.go\n"
    diff = runner.invoke(app, [*go_command, "--diff"])
    assert diff.exit_code == 1
    assert "+++ b/a.go" in diff.stdout
    assert '+func main() { println("hello") }' in diff.stdout
    assert "b.py" not in diff.stdout
    assert source.read_bytes() == before


@requires_gofmt
@pytest.mark.skipif(not supports_write(), reason="write requires openat support")
def test_go_write_uses_guarded_common_workflow(tmp_path: Path) -> None:
    go_file = tmp_path / "a.go"
    go_file.write_bytes(b"package main\nfunc main(){}\n")
    python_file = tmp_path / "keep.py"
    python_file.write_bytes(b"a=1\n")
    result = runner.invoke(app, ["format", str(tmp_path), "--language=go", "--write"])
    assert result.exit_code == 0
    assert result.stdout == "Updated 1 file.\n"
    assert go_file.read_bytes() == b"package main\n\nfunc main() {}\n"
    assert python_file.read_bytes() == b"a=1\n"


@requires_gofmt
def test_gofmt_error_preserves_original_files(tmp_path: Path) -> None:
    (tmp_path / "a.go").write_bytes(b"package main\nfunc main(){}\n")
    (tmp_path / "z.go").write_bytes(b"package main\nfunc main(\n")
    result = runner.invoke(app, ["format", str(tmp_path), "--language=go", "--diff"])
    assert result.exit_code == 2
    assert result.stdout == ""
    assert "gofmt failed on 'z.go'" in result.stderr


def test_go_format_reports_missing_tool(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "sample.go").write_bytes(b"package demo\n")
    monkeypatch.setattr(external_formatter, "executable", lambda _: None)
    result = runner.invoke(app, ["format", str(tmp_path), "--language=go"])
    assert result.exit_code == 2
    assert "gofmt is required" in result.stderr


@requires_gofmt
def test_go_check_reports_first_changed_line_without_writing(tmp_path: Path) -> None:
    nested = tmp_path / "nested"
    nested.mkdir()
    source = nested / "needs format.go"
    before = b"package demo\n\nfunc value()int{return 1}\n"
    source.write_bytes(before)
    (tmp_path / "ignored.py").write_bytes(b"import os\n")
    command = ["check", str(tmp_path), "--language", "go"]

    result = runner.invoke(app, [*command, "--format=json"])
    assert result.exit_code == 1
    assert result.stderr == ""
    findings = json.loads(result.stdout)["diagnostics"]
    assert len(findings) == 1
    assert findings[0]["code"] == "GO001"
    assert findings[0]["path"] == "nested/needs format.go"
    assert (findings[0]["line"], findings[0]["column"]) == (3, 1)

    annotation = runner.invoke(app, [*command, "--format=github"])
    assert annotation.exit_code == 1
    assert "::warning file=nested/needs format.go,line=3,col=1,title=GO001::" in annotation.stdout
    assert source.read_bytes() == before

    source.write_bytes(b"package demo\n\nfunc value() int { return 1 }\n")
    clean = runner.invoke(app, command)
    assert clean.exit_code == 0
    assert clean.stdout == "No Go formatting findings.\n"


@requires_gofmt
def test_go_check_operational_errors_emit_no_partial_report(tmp_path: Path) -> None:
    (tmp_path / "a.go").write_bytes(b"package demo\nfunc example(){}\n")
    (tmp_path / "z.go").write_bytes(b"package demo\nfunc example(\n")

    result = runner.invoke(app, ["check", str(tmp_path), "--language=go", "--format=json"])

    assert result.exit_code == 2
    assert result.stdout == ""
    assert "gofmt failed on 'z.go'" in result.stderr


@requires_gofmt
def test_go_check_streaming_preserves_the_aggregate_proposal_budget(tmp_path, monkeypatch):
    original = b"package demo\n\nvar value=1\n"
    formatted = b"package demo\n\nvar value = 1\n"
    files = [tmp_path / name for name in ("a.go", "z.go")]
    for file in files:
        file.write_bytes(original)
    budget = 2 * (len(original) + len(formatted)) - 1
    monkeypatch.setattr(source_edit, "_MAX_CHANGE_BYTES", budget)

    result = runner.invoke(app, ["check", str(tmp_path), "--language=go", "--format=json"])

    assert result.exit_code == 2
    assert result.stdout == ""
    assert "Edit proposals exceed" in result.stderr
    assert "at 'z.go'" in result.stderr
    assert all(file.read_bytes() == original for file in files)
