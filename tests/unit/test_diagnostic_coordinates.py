import ast
import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from codalume.cli import app
from codalume.discovery import executable

_PYTHON = 'def sample():\n\treturn ("é🚀", missing)\n'
_JAVASCRIPT = 'const marker = "é🚀";\texport const equivalent = (value) => value == 1;\n'
_GO = 'package demo\nvar Banner = "é🚀";\tfunc Measure(first, second int) {}\n'


@pytest.mark.parametrize(
    ("filename", "source", "command", "options", "code", "expected"),
    [
        pytest.param(
            "source.py", _PYTHON, "check", ["--isolated"], "F821", (2, 16, 2, 23), id="ruff"
        ),
        pytest.param(
            "source.js",
            _JAVASCRIPT,
            "check",
            ["--language=javascript", "--lint", "--isolated"],
            "lint/suspicious/noDoubleEquals",
            (1, 65, 1, 67),
            marks=pytest.mark.skipif(executable("biome") is None, reason="Biome is unavailable"),
            id="biome",
        ),
        pytest.param(
            "source.go",
            _GO,
            "readability",
            ["--language=go", "--max-parameters=1"],
            "GO002",
            (2, 24, 2, 25),
            marks=pytest.mark.skipif(
                executable("codalume-go-readability") is None, reason="Go helper is unavailable"
            ),
            id="go",
        ),
    ],
)
def test_schema_v1_preserves_existing_tool_coordinates(
    tmp_path: Path,
    filename: str,
    source: str,
    command: str,
    options: list[str],
    code: str,
    expected: tuple[int, int, int, int],
) -> None:
    (tmp_path / filename).write_bytes(source.encode())
    result = CliRunner().invoke(app, [command, str(tmp_path), "--format=json", *options])
    assert result.exit_code == 1, result.stderr
    report = json.loads(result.stdout)
    assert report["schema_version"] == 1
    [finding] = [row for row in report["diagnostics"] if row["code"] == code]
    assert tuple(finding[key] for key in ("line", "column", "end_line", "end_column")) == expected


def test_python_ast_and_indent_use_byte_offsets(tmp_path: Path) -> None:
    [name] = [node for node in ast.walk(ast.parse(_PYTHON)) if isinstance(node, ast.Name)]
    assert (name.lineno, name.col_offset, name.end_col_offset) == (2, 19, 26)

    (tmp_path / "nested.py").write_bytes(
        'def outer():\n\tmarker = "é🚀"\n\tdef inner():\n\t\treturn marker\n'.encode()
    )
    result = CliRunner().invoke(
        app, ["readability", str(tmp_path), "--max-function-lines=1", "--format=json"]
    )
    assert result.exit_code == 1, result.stderr
    outer, inner = json.loads(result.stdout)["diagnostics"]
    assert (outer["line"], outer["column"]) == (1, 1)
    assert (inner["line"], inner["column"], inner["end_column"]) == (3, 2, 3)
