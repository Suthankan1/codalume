import ast
import json
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from codalume.cli import app
from codalume.discovery import executable

_BOM = b"\xef\xbb\xbf"
_HAS_BIOME = executable("biome") is not None
_HAS_GO_HELPER = executable("codalume-go-readability") is not None


@pytest.mark.parametrize(
    ("filename", "content", "args", "code", "columns"),
    [
        pytest.param(
            "sample.py",
            b"print(missing)\r\n",
            ["check", "--isolated"],
            "F821",
            (7, 14),
            id="ruff",
        ),
        pytest.param(
            "sample.py",
            b"def sample():\r\n    return 1\r\n",
            ["readability", "--max-function-lines=1"],
            "PY001",
            (1, 2),
            id="python-ast",
        ),
        pytest.param(
            "sample.js",
            b"export const ok = (x) => x == 1;\r\n",
            ["check", "--language=javascript", "--lint", "--isolated"],
            "lint/suspicious/noDoubleEquals",
            (29, 31),
            marks=pytest.mark.skipif(not _HAS_BIOME, reason="Biome is unavailable"),
            id="biome",
        ),
        pytest.param(
            "sample.go",
            b"package test; func Sample(a, b int) {}\r\n",
            ["readability", "--language=go", "--max-parameters=1"],
            "GO002",
            (18, 19),
            marks=pytest.mark.skipif(not _HAS_GO_HELPER, reason="Go helper is unavailable"),
            id="go",
        ),
    ],
)
def test_schema_v1_first_line_positions_with_utf8_bom_and_crlf(
    tmp_path: Path,
    filename: str,
    content: bytes,
    args: list[str],
    code: str,
    columns: tuple[int, int],
) -> None:
    original = _BOM + content
    path = tmp_path / filename
    path.write_bytes(original)
    result = CliRunner().invoke(app, [args[0], str(tmp_path), "--format=json", *args[1:]])
    assert result.exit_code == 1, result.stderr
    [finding] = [item for item in json.loads(result.stdout)["diagnostics"] if item["code"] == code]
    assert (finding["line"], finding["end_line"]) == (1, 1)
    assert (finding["column"], finding["end_column"]) == columns
    assert path.read_bytes() == original


def test_python_legacy_encoding_is_accepted_by_ast_and_rejected_by_ruff_stdin(
    tmp_path: Path,
) -> None:
    path = tmp_path / "latin1.py"
    path.write_bytes(b'# coding: latin-1\r\ndef run():\r\n\treturn ("caf\xe9", missing)\r\n')
    cli = CliRunner()
    readability = cli.invoke(
        app, ["readability", str(tmp_path), "--max-function-lines=1", "--format=json"]
    )
    assert readability.exit_code == 1, readability.stderr
    [finding] = json.loads(readability.stdout)["diagnostics"]
    assert (finding["code"], finding["line"], finding["column"]) == ("PY001", 2, 1)

    lint = cli.invoke(app, ["check", str(tmp_path), "--isolated", "--format=json"])
    assert lint.exit_code == 2
    assert lint.stdout == ""
    assert "valid UTF-8" in lint.stderr


def test_python_f_string_error_may_reference_synthetic_text() -> None:
    source = 'print(f"{é+}")\n'
    with pytest.raises(SyntaxError) as caught:
        ast.parse(source)
    error = caught.value
    if sys.version_info < (3, 12):
        assert (error.text, error.offset, error.end_offset) == ("(é+)\n", 4, 5)
    else:
        assert (error.text, error.offset, error.end_offset) == (source, 11, 12)


@pytest.mark.skipif(not _HAS_GO_HELPER, reason="Go helper is unavailable")
def test_go_eof_position_can_exceed_the_visible_line(tmp_path: Path) -> None:
    (tmp_path / "eof.go").write_bytes(b"package test\nfunc Broken(\n")
    result = CliRunner().invoke(
        app, ["readability", str(tmp_path), "--language=go", "--max-parameters=1", "--format=json"]
    )
    assert result.exit_code == 1, result.stderr
    [finding] = json.loads(result.stdout)["diagnostics"]
    assert (finding["code"], finding["line"], finding["column"], finding["end_column"]) == (
        "GO000",
        2,
        14,
        15,
    )
