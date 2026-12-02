import json
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from codalume import go_readability
from codalume.cli import app
from codalume.discovery import executable
from codalume.source_io import MAX_SOURCE_BYTES

runner = CliRunner()
requires_helper = pytest.mark.skipif(
    executable("codalume-go-readability") is None, reason="Go readability helper is unavailable"
)


def arguments(root: Path, limit: int = 1) -> list[str]:
    return [
        "readability",
        str(root),
        "--language=go",
        f"--max-parameters={limit}",
        "--format=json",
    ]


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ([], "requires an explicit --max-parameters"),
        (["--max-nesting=-1"], "Invalid value"),
    ],
)
def test_go_readability_reports_threshold_errors(tmp_path, options, message):
    result = runner.invoke(
        app, ["readability", str(tmp_path), "--language=go", "--format=json", *options]
    )

    assert result.exit_code == 2
    assert result.stdout == ""
    assert message in result.stderr


def test_go_readability_requires_optional_helper(tmp_path, monkeypatch):
    (tmp_path / "sample.go").write_bytes(b"package demo\n")
    monkeypatch.setattr(go_readability, "executable", lambda name: None)

    result = runner.invoke(app, arguments(tmp_path))

    assert result.exit_code == 2
    assert result.stdout == ""
    assert "codalume-go-readability on PATH" in result.stderr


@requires_helper
def test_go_readability_counts_inputs_and_preserves_physical_positions(tmp_path: Path) -> None:
    source = tmp_path / "a sample.go"
    content = (
        b"package demo\n"
        b"\n"
        b"func Zero() {}\n"
        b"func Grouped(a, b string, rest ...int) {}\n"
        b"func Unnamed(string, []int) {}\n"
        b"func Identity[T any](value T) T { return value }\n"
        b"\n"
        b"//line decoy.go:900\n"
        b"func (receiver Widget) Method(x, y int) (int, error) { return 0, nil }\n"
        b'func init() { panic("fixture must not execute") }\n'
    )
    source.write_bytes(content)
    python = tmp_path / "ignored.py"
    python.write_bytes(b"def broken(:\n")
    (tmp_path / "pyproject.toml").write_bytes(b"{invalid")

    result = runner.invoke(app, arguments(tmp_path))

    assert result.exit_code == 1, result.stderr
    assert result.stderr == ""
    report = json.loads(result.stdout)
    assert report["schema_version"] == 1
    findings = report["diagnostics"]
    assert [(d["path"], d["code"], d["line"], d["column"], d["severity"]) for d in findings] == [
        ("a sample.go", "GO002", 4, 1, "warning"),
        ("a sample.go", "GO002", 5, 1, "warning"),
        ("a sample.go", "GO002", 9, 1, "warning"),
    ]
    assert [d["message"] for d in findings] == [
        "Function 'Grouped' declares 3 parameters (limit 1).",
        "Function 'Unnamed' declares 2 parameters (limit 1).",
        "Function 'Method' declares 2 parameters (limit 1).",
    ]
    clean = runner.invoke(app, arguments(tmp_path, limit=3))
    assert clean.exit_code == 0, clean.stderr
    assert json.loads(clean.stdout) == {"schema_version": 1, "diagnostics": []}
    assert source.read_bytes() == content


@requires_helper
def test_go_readability_reports_the_physical_parse_error(tmp_path: Path) -> None:
    source = tmp_path / "broken.go"
    original = b"package demo\n\n//line decoy.go:900\nfunc broken( {\n"
    source.write_bytes(original)

    result = runner.invoke(app, arguments(tmp_path))

    assert result.exit_code == 1, result.stderr
    [finding] = json.loads(result.stdout)["diagnostics"]
    assert (finding["path"], finding["code"], finding["line"], finding["column"]) == (
        "broken.go",
        "GO000",
        4,
        14,
    )
    assert finding["severity"] == "error"
    assert source.read_bytes() == original


@requires_helper
def test_go_span_reports_physical_methods_above_limit(tmp_path: Path) -> None:
    source = tmp_path / "methods.go"
    original = (
        b"package demo\n\n"
        b"type T struct{}\n"
        b"//line decoy.go:900\n"
        b"func (T) Measure(a, b int) {\n"
        b"    _ = func() {\n"
        b"    }\n"
        b"}\n"
        b"func small() {}\n"
    )
    source.write_bytes(original)
    command = ["readability", str(tmp_path), "--language=go", "--format=json"]

    span = runner.invoke(app, [*command, "--max-function-lines=3"])
    assert span.exit_code == 1, span.stderr
    [finding] = json.loads(span.stdout)["diagnostics"]
    assert (finding["code"], finding["line"], finding["column"]) == ("GO003", 5, 1)
    assert finding["message"] == "Function 'Measure' spans 4 lines (limit 3)."

    at_limit = runner.invoke(app, [*command, "--max-function-lines=4"])
    assert at_limit.exit_code == 0, at_limit.stderr
    assert json.loads(at_limit.stdout)["diagnostics"] == []

    both = runner.invoke(app, [*command, "--max-function-lines=3", "--max-parameters=1"])
    assert both.exit_code == 1, both.stderr
    assert [row["code"] for row in json.loads(both.stdout)["diagnostics"]] == ["GO002", "GO003"]
    assert source.read_bytes() == original


@pytest.mark.parametrize(
    ("version", "end_line", "error"),
    [
        (1, None, "Rebuild codalume-go-readability"),
        (2, None, "invalid diagnostics"),
        (2, 0, "invalid diagnostics"),
        (2, 100, "invalid diagnostics"),
        (2, True, "invalid diagnostics"),
    ],
)
def test_go_span_rejects_incompatible_and_invalid_helper_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, version: int, end_line: object, error: str
) -> None:
    (tmp_path / "example.go").write_bytes(b"package demo\nfunc Example() {}\n")
    monkeypatch.setattr(go_readability, "executable", lambda _: "helper")
    item = {"name": "Example", "line": 2, "column": 1, "parameters": 0, "end_line": end_line}
    report = {"schema_version": version, "functions": [item], "parse_error": None}

    def tool(command, **kwargs):
        assert command == ["helper", "--function-span"]
        return subprocess.CompletedProcess(command, 0, json.dumps(report).encode())

    monkeypatch.setattr(go_readability, "run_tool", tool)
    result = runner.invoke(
        app,
        ["readability", str(tmp_path), "--language=go", "--max-function-lines=1", "--format=json"],
    )
    assert result.exit_code == 2
    assert result.stdout == ""
    assert error in result.stderr


@requires_helper
def test_go_nesting_preserves_independent_thresholds(tmp_path: Path) -> None:
    source = tmp_path / "nested.go"
    original = (
        b"package demo\n//line mapped.go:900\nfunc Visit(a, b int) {\n for { if true {} }\n}\n"
    )
    source.write_bytes(original)
    command = ["readability", str(tmp_path), "--language=go", "--format=json"]

    result = runner.invoke(
        app, [*command, "--max-nesting=1", "--max-parameters=1", "--max-function-lines=2"]
    )
    assert result.exit_code == 1, result.stderr
    findings = json.loads(result.stdout)["diagnostics"]
    assert [row["code"] for row in findings] == ["GO002", "GO003", "GO004"]
    assert all((row["line"], row["column"]) == (3, 1) for row in findings)
    assert findings[-1]["message"] == "Function 'Visit' reaches control-flow depth 2 (limit 1)."

    clean = runner.invoke(app, [*command, "--max-nesting=2"])
    assert clean.exit_code == 0, clean.stderr
    assert json.loads(clean.stdout)["diagnostics"] == []
    assert source.read_bytes() == original


@pytest.mark.parametrize(
    ("version", "depth", "error"),
    [
        (1, 1, "Rebuild codalume-go-readability"),
        (2, 1, "Rebuild codalume-go-readability"),
        (3, None, "invalid diagnostics"),
        (3, -1, "invalid diagnostics"),
        (3, False, "invalid diagnostics"),
    ],
)
def test_go_nesting_validates_helper_response(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, version: int, depth: object, error: str
) -> None:
    (tmp_path / "example.go").write_bytes(b"package demo\nfunc Example() {}\n")
    monkeypatch.setattr(go_readability, "executable", lambda _: "helper")
    item = {
        "name": "Example",
        "line": 2,
        "column": 1,
        "parameters": 0,
        "end_line": 2,
        "nesting": depth,
    }
    report = {"schema_version": version, "functions": [item], "parse_error": None}

    def tool(command, **kwargs):
        assert command == ["helper", "--nesting"]
        return subprocess.CompletedProcess(command, 0, json.dumps(report).encode())

    monkeypatch.setattr(go_readability, "run_tool", tool)
    result = runner.invoke(
        app, ["readability", str(tmp_path), "--language=go", "--max-nesting=0", "--format=json"]
    )
    assert result.exit_code == 2
    assert result.stdout == ""
    assert error in result.stderr


@pytest.mark.parametrize("failure", ["status", "schema", "location"])
def test_go_readability_late_helper_failure_has_no_partial_stdout(tmp_path, monkeypatch, failure):
    first = b"package first\n"
    second = b"package second\n"
    (tmp_path / "a.go").write_bytes(first)
    (tmp_path / "z.go").write_bytes(second)
    monkeypatch.setattr(go_readability, "executable", lambda name: "/local/codalume-go-readability")
    seen = []

    def mock_tool(command, *, cwd, env, content):
        seen.append(content)
        assert command == ["/local/codalume-go-readability"]
        function = {"name": "sample", "line": 1, "column": 1, "parameters": 3}
        data = {"schema_version": 1, "functions": [function], "parse_error": None}
        if content == second:
            if failure == "status":
                return subprocess.CompletedProcess(command, 2, b"")
            if failure == "schema":
                data["schema_version"] = 2
            else:
                function["column"] = 0
        return subprocess.CompletedProcess(command, 0, json.dumps(data).encode())

    monkeypatch.setattr(go_readability, "run_tool", mock_tool)
    result = runner.invoke(app, arguments(tmp_path))

    assert result.exit_code == 2
    assert result.stdout == ""
    assert "z.go" in result.stderr
    assert seen == [first, second]


def test_go_readability_rejects_an_oversized_source_before_tool_execution(tmp_path, monkeypatch):
    source = tmp_path / "large.go"
    with source.open("wb") as handler:
        handler.truncate(MAX_SOURCE_BYTES + 1)
    monkeypatch.setattr(go_readability, "executable", lambda name: "unused")

    def unexpected_call(*args, **kwargs):
        pytest.fail("The helper ran for an oversized source")

    monkeypatch.setattr(go_readability, "run_tool", unexpected_call)
    result = runner.invoke(app, arguments(tmp_path))

    assert result.exit_code == 2
    assert result.stdout == ""
    assert "8 MiB limit" in result.stderr
