import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from codalume import external_formatter
from codalume.cli import app
from codalume.discovery import executable
from codalume.source_edit import supports_write

runner = CliRunner()
requires_formatter = pytest.mark.skipif(
    executable("google-java-format") is None, reason="Google Java Format is unavailable"
)


def test_scan_lists_java_and_excludes_maven_build_output(tmp_path: Path) -> None:
    (tmp_path / "Widget.java").write_bytes(b"class Widget {}\n")
    (tmp_path / "target").mkdir()
    (tmp_path / "target" / "Generated.java").write_bytes(b"class Generated {}\n")
    result = runner.invoke(app, ["scan", str(tmp_path)])
    assert result.exit_code == 0
    assert result.stdout == "java\tWidget.java\n"


@requires_formatter
def test_java_preview_keeps_unused_imports_and_explicit_syntax(tmp_path: Path) -> None:
    source = tmp_path / "Widget.java"
    before = b"import java.util.List;\nclass Widget{\nfinal public int value(){return 1;}\n}\n"
    source.write_bytes(before)
    (tmp_path / "other.py").write_bytes(b"x=1\n")

    cmd = ["format", str(tmp_path), "--language", "java"]
    check = runner.invoke(app, cmd)
    assert check.exit_code == 1
    assert check.stdout == "Would change Widget.java\n"
    diff = runner.invoke(app, [*cmd, "--diff"])
    assert diff.exit_code == 1
    assert "-import java.util.List;" not in diff.stdout
    assert "+  final public int value() {" in diff.stdout
    assert "other.py" not in diff.stdout
    assert source.read_bytes() == before


@requires_formatter
@pytest.mark.skipif(not supports_write(), reason="write requires openat support")
def test_java_write_is_explicit(tmp_path: Path) -> None:
    source = tmp_path / "Widget.java"
    source.write_bytes(b"class Widget{}\n")
    cmd = ["format", str(tmp_path), "--language=java"]
    result = runner.invoke(app, [*cmd, "--write"])
    assert result.exit_code == 0
    assert source.read_bytes() == b"class Widget {}\n"
    assert runner.invoke(app, cmd).exit_code == 0


@requires_formatter
def test_java_parse_error_reports_file_and_leaves_source_alone(tmp_path: Path) -> None:
    source = tmp_path / "Broken.java"
    content = b"public class Broken {\n"
    source.write_bytes(content)
    result = runner.invoke(app, ["format", str(tmp_path), "--language=java", "--diff"])
    assert result.exit_code == 2
    assert result.stdout == ""
    assert "google-java-format failed on 'Broken.java'" in result.stderr
    assert source.read_bytes() == content


def test_java_requires_external_formatter(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "Sample.java").write_bytes(b"class Sample {}\n")
    monkeypatch.setattr(external_formatter, "executable", lambda _: None)
    result = runner.invoke(app, ["format", str(tmp_path), "--language=java"])
    assert result.exit_code == 2
    assert "google-java-format is required" in result.stderr
    check = runner.invoke(app, ["check", str(tmp_path), "--language=java", "--format=json"])
    assert check.exit_code == 2
    assert check.stdout == ""
    assert "google-java-format is required" in check.stderr


@requires_formatter
def test_java_check_reports_first_change_in_each_format(tmp_path: Path) -> None:
    nested = tmp_path / "nested"
    nested.mkdir()
    source = nested / "Widget sample.java"
    before = b"class Widget {\n  int value(){return 1;}\n}\n"
    source.write_bytes(before)
    (tmp_path / "other.py").write_bytes(b"import os\n")
    args = ["check", str(tmp_path), "--language=java"]
    message = (
        "File needs google-java-format formatting. "
        "Preview it with codalume format --language java --diff."
    )

    result = runner.invoke(app, args)
    assert result.exit_code == 1, result.stderr
    assert result.stdout == f"nested/Widget sample.java:2:1 JAVA001 {message}\n"

    result = runner.invoke(app, [*args, "--format=json"])
    assert result.exit_code == 1, result.stderr
    assert json.loads(result.stdout) == {
        "schema_version": 1,
        "diagnostics": [
            {
                "path": "nested/Widget sample.java",
                "line": 2,
                "column": 1,
                "end_line": 2,
                "end_column": 1,
                "code": "JAVA001",
                "message": message,
                "severity": "warning",
            }
        ],
    }

    result = runner.invoke(app, [*args, "--format=github"])
    assert result.exit_code == 1, result.stderr
    assert result.stdout == (
        f"::warning file=nested/Widget sample.java,line=2,col=1,title=JAVA001::{message}\n"
    )
    assert source.read_bytes() == before

    source.write_bytes(b"class Widget {}\n")
    clean = runner.invoke(app, args)
    assert clean.exit_code == 0, clean.stderr
    assert clean.stdout == "No Java formatting findings.\n"


@requires_formatter
def test_java_check_formatter_error_keeps_json_stdout_empty(tmp_path: Path) -> None:
    first = tmp_path / "A.java"
    first.write_bytes(b"class A{}\n")
    last = tmp_path / "Z.java"
    last.write_bytes(b"class Z{\n")
    result = runner.invoke(app, ["check", str(tmp_path), "--language=java", "--format=json"])
    assert result.exit_code == 2
    assert result.stdout == ""
    assert "google-java-format failed on 'Z.java'" in result.stderr
    assert first.read_bytes() == b"class A{}\n"
    assert last.read_bytes() == b"class Z{\n"
