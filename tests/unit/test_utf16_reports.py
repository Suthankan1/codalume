import json
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from codalume.cli import app
from codalume.coordinates import CoordinateError, utf16_diagnostics
from codalume.diagnostics import Diagnostic
from codalume.discovery import executable

runner = CliRunner()
_PY = 'def sample():\n\treturn ("é🚀", missing)\n'
_JS = '\ufeffconst marker = "é🚀";\texport const equivalent = (value) => value == 1;\r\n'
_GO = '\ufeffpackage test; var Banner = "é🚀";\tfunc Measure(first, second int) {}\r\n'


@pytest.mark.parametrize(
    ("filename", "source", "command", "options", "marker", "code"),
    [
        pytest.param("sample.py", _PY, "check", ["--isolated"], "missing", "F821", id="ruff"),
        pytest.param(
            "sample.js",
            _JS,
            "check",
            ["--language=javascript", "--lint", "--isolated"],
            "==",
            "lint/suspicious/noDoubleEquals",
            marks=pytest.mark.skipif(executable("biome") is None, reason="Biome is unavailable"),
            id="biome",
        ),
        pytest.param(
            "sample.go",
            _GO,
            "readability",
            ["--language=go", "--max-parameters=1"],
            "f",
            "GO002",
            marks=pytest.mark.skipif(
                executable("codalume-go-readability") is None, reason="Go helper is unavailable"
            ),
            id="go",
        ),
        pytest.param(
            "broken.py",
            'print("é🚀") stray\n',
            "readability",
            [],
            "stray",
            "PY000",
            id="python-parser",
        ),
    ],
)
def test_json_v2_maps_ranges_against_guarded_snapshots(
    tmp_path: Path,
    filename: str,
    source: str,
    command: str,
    options: list[str],
    marker: str,
    code: str,
) -> None:
    path = tmp_path / filename
    original = source.encode()
    path.write_bytes(original)
    args = [command, str(tmp_path), *options]
    old = runner.invoke(app, [*args, "--format=json"])
    new = runner.invoke(app, [*args, "--format=json-v2"])
    assert old.exit_code == 1, old.stderr
    assert new.exit_code == 1, new.stderr
    baseline = json.loads(old.stdout)
    report = json.loads(new.stdout)
    assert baseline["schema_version"] == 1 and "column_encoding" not in baseline
    assert (report["schema_version"], report["column_encoding"]) == (2, "utf-16")
    [old_finding] = [item for item in baseline["diagnostics"] if item["code"] == code]
    [finding] = [item for item in report["diagnostics"] if item["code"] == code]
    line = source.removeprefix("\ufeff").splitlines()[finding["line"] - 1]
    left, token, _ = line.partition(marker)
    assert token == marker
    assert finding == {
        **old_finding,
        "column": len(left.encode("utf-16-le")) // 2 + 1,
        "end_column": len((left + token).encode("utf-16-le")) // 2 + 1,
    }
    assert path.read_bytes() == original


def test_json_v2_audit_and_clean_report(tmp_path: Path) -> None:
    args = ["audit", str(tmp_path), "--check=python", "--check=go", "--format=json-v2"]
    empty = runner.invoke(app, args)
    assert empty.exit_code == 0
    assert json.loads(empty.stdout) == {
        "schema_version": 2,
        "column_encoding": "utf-16",
        "diagnostics": [],
    }

    (tmp_path / "a.py").write_bytes(_PY.encode())
    (tmp_path / "b.py").write_bytes(_PY.encode())
    result = runner.invoke(app, args)
    assert result.exit_code == 1, result.stderr
    assert [
        (item["path"], item["column"]) for item in json.loads(result.stdout)["diagnostics"]
    ] == [("a.py", 17), ("b.py", 17)]


@pytest.mark.skipif(executable("gofmt") is None, reason="gofmt is unavailable")
def test_json_v2_combines_formatting_and_lint_in_one_report(tmp_path: Path) -> None:
    (tmp_path / "a.go").write_bytes(b"package demo\nfunc Run(){}\n")
    (tmp_path / "b.py").write_bytes(_PY.encode())
    result = runner.invoke(
        app, ["audit", str(tmp_path), "--check=python", "--check=go", "--format=json-v2"]
    )
    assert result.exit_code == 1, result.stderr
    report = json.loads(result.stdout)
    assert report["column_encoding"] == "utf-16"
    assert [(d["path"], d["code"], d["column"]) for d in report["diagnostics"]] == [
        ("a.go", "GO001", 1),
        ("b.py", "F821", 17),
    ]


@pytest.mark.skipif(
    executable("codalume-go-readability") is None, reason="Go helper is unavailable"
)
def test_json_v2_rejects_unverifiable_go_eof_without_partial_results(tmp_path: Path) -> None:
    (tmp_path / "a.go").write_bytes(_GO.encode())
    (tmp_path / "z.go").write_bytes(b"package test\nfunc Broken(\n")
    args = ["readability", str(tmp_path), "--language=go", "--max-parameters=1"]
    old = runner.invoke(app, [*args, "--format=json"])
    assert old.exit_code == 1, old.stderr
    assert [item["code"] for item in json.loads(old.stdout)["diagnostics"]] == ["GO002", "GO000"]
    result = runner.invoke(app, [*args, "--format=json-v2"])
    assert result.exit_code == 2
    assert result.stdout == ""
    assert "Could not normalize diagnostic coordinates for 'z.go'" in result.stderr


@pytest.mark.skipif(executable("biome") is None, reason="Biome is unavailable")
def test_json_v2_biome_respects_carriage_return_lines(tmp_path: Path) -> None:
    (tmp_path / "sample.js").write_bytes(
        'const marker = "é🚀";\rexport const f = x => x == 1;\n'.encode()
    )
    result = runner.invoke(
        app,
        [
            "check",
            str(tmp_path),
            "--language=javascript",
            "--lint",
            "--isolated",
            "--format=json-v2",
        ],
    )
    assert result.exit_code == 1, result.stderr
    [finding] = [
        row
        for row in json.loads(result.stdout)["diagnostics"]
        if row["code"] == "lint/suspicious/noDoubleEquals"
    ]
    assert (finding["line"], finding["column"]) == (2, 25)


def test_json_v2_requires_an_original_python_parser_line(tmp_path: Path) -> None:
    (tmp_path / "fstring.py").write_bytes('print(f"{é+}")\n'.encode())
    result = runner.invoke(app, ["readability", str(tmp_path), "--format=json-v2"])
    if sys.version_info < (3, 12):
        assert result.exit_code == 2
        assert result.stdout == ""
        assert "Could not normalize Python parser coordinates" in result.stderr
    else:
        assert result.exit_code == 1, result.stderr
        [finding] = json.loads(result.stdout)["diagnostics"]
        assert (finding["code"], finding["column"]) == ("PY000", 11)


@pytest.mark.parametrize(("line", "column"), [(1, 2), (1, 6), (3, 1)])
def test_utf16_rejects_invalid_byte_offsets_and_lines(line: int, column: int) -> None:
    finding = Diagnostic("example", line, column, line, column, "ERR", "Error", "error")
    with pytest.raises(CoordinateError, match="Could not normalize diagnostic coordinates"):
        list(utf16_diagnostics([finding], "🚀\n", byte_columns=True))
