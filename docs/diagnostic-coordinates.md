# Diagnostic coordinate contract

JSON schema v1 uses physical, 1-based lines and positive, 1-based columns
relative to each line. Columns preserve the analyzed tool's units. End
positions from Ruff and Biome are exclusive. Codalume's declaration
warnings select a one-column range at the start of the reported statement.
Text and GitHub annotations use the same start coordinates.

## Reproducible measurements

Run the coordinate regression suite with Ruff 0.17.6, Biome 2.6.9 and the
optional Go helper on PATH. These values were measured on arm64 macOS
with CPython 3.14.6 and Go 1.26.0. The fixtures place a tab, an accented
character and an astral character before the token.

```sh
uv run --locked pytest -q tests/unit/test_diagnostic_coordinates.py
```

| Producer and marker | Reported start column | Unicode code points | UTF-8 bytes | UTF-16 units |
| --- | ---: | ---: | ---: | ---: |
| Ruff F821, `missing` in a tab-indented Python return | 16 | 16 | 20 | 17 |
| Python AST, the same `missing` token | 20 | 16 | 20 | 17 |
| Biome lint, `==` after a string and a tab | 65 | 65 | 69 | 66 |
| Go helper GO002, `func` after a string and a tab | 24 | 20 | 24 | 21 |

All columns in the table are expressed as 1-based for comparison. Python's
raw AST offset for `missing` is 19. Codalume adds one to AST statement
offsets for Python readability warnings. A tab counts as one byte at an
indented declaration. `PY000` uses the Python interpreter's
`SyntaxError` coordinates with the usual positive fallback. Formatting
diagnostics point at column 1 of the reported changed line.
[Python AST position reference](https://docs.python.org/3/library/ast.html#ast.AST)

## Editor compatibility

VS Code's extension API models columns as UTF-16 code units. The documented
task matcher forwards the reported numeric column as-is. For the fixtures
above, a consumer using UTF-16 would target one-based columns 17, 66, and 21
for the Ruff, Biome, and Go markers. Measuring display width would be a
different operation, since tabs can fill multiple visual cells. The
Unicode comparison verifies CLI output and computes the UTF-16 equivalents.
[VS Code position API](https://code.visualstudio.com/api/references/vscode-api#Position)

Keep these coordinates in v1. A future reporting contract should explicitly
name its coordinate units and convert with the same source snapshot before
emitting any editor-normalized offsets. Preserve the existing v1 fields
and values for current consumers.

See the [opt-in UTF-16 design](utf16-diagnostic-design.md) for a proposed v2
contract and an example of conversion against the analyzed snapshots.
