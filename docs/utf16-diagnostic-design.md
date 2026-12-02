# Opt-in UTF-16 diagnostic reports

The existing [diagnostic contract](diagnostic-coordinates.md) preserves each
tool's column units. Editors that use UTF-16 need a consistent coordinate
system. Use `--format json-v2` with `check`, `readability`, or `audit` to
select a report with UTF-16 columns. JSON v1 remains available through
`--format json`. Text and GitHub annotations retain their existing columns.

## Output contract

The [v2 example](examples/diagnostics-v2.json) keeps the
diagnostic fields and adds top-level `schema_version: 2` and
`column_encoding: "utf-16"`. Lines and columns are one-based. Start
positions are inclusive and end positions are exclusive. A column at
the end of a line points just after its last UTF-16 code unit.
Non-BMP characters occupy two UTF-16 code units. Tabs occupy one code
unit, regardless of their display width. A client using VS Code
`Position` subtracts one from the reported line and column.
[VS Code position API](https://code.visualstudio.com/api/references/vscode-api#Position)

Keeping one output selector avoids legitimate ambiguity between a report
format and a separately supplied encoding or schema flag. Converting in
an editor would require the editor's buffer to match the bytes used by the
tool. A separate explicit report lets Codalume convert against the snapshot
actually analyzed. Existing integration behavior stays available.

## Conversion boundary

Convert within the adapter's snapshot lifetime. Ruff and Biome findings use
code-point columns in the tested fixtures. Go helper positions count UTF-8
bytes. Python AST warning columns count UTF-8 bytes in the interpreter's
decoded source. For the tested CPython 3.11 through 3.15 versions, a
`SyntaxError` at `stray` after `print("é🚀") ` had code-point columns
13–18. The equivalent UTF-16 range is 14–19. Python parser conversion
requires the exception's text to match the original line and both
endpoints to fall within that line.

For Python source, resolve the BOM or encoding cookie with
`tokenize.detect_encoding` when recovering decoded text. AST byte
coordinates then refer to the UTF-8 representation of that text.
Ruff, Biome, and Go use UTF-8 snapshot text. Conversion decodes strictly,
preserves physical line numbering, and excludes line terminators from
column calculations. [Python tokenizer
encoding detection](https://docs.python.org/3/library/tokenize.html#tokenize.detect_encoding)

Allow an empty final line where the producer reports EOF. Reject out-of-
range positions, byte offsets inside a multibyte character, and end
positions before the start. Treat a conversion failure as status 2 and
emit no partial report. Existing one-column warnings at ASCII declaration
starts can preserve that one-character range.

## Resource limits and compatibility

Conversion inspects only the diagnostic lines and shares the prefix
calculation when multiple findings use a line. Decoded text stays attached
to a bounded snapshot. Ruff uses its existing worker window. Source-byte
and diagnostic budgets apply, and conversion uses the original snapshot.

## Measured source and parser boundaries

The boundary tests replay these observations with the pinned Ruff 0.17.6,
Biome 2.6.9, and Go 1.26.0 helper. The BOM fixtures start at the same
physical line and use CRLF line endings.

| Producer | Current v1 range | v2 behavior |
| --- | --- | --- |
| Ruff F821 with a BOM | `missing` at columns 7–14. Ruff has already excluded the BOM. | Use decoded text after the leading BOM. The ASCII fixture remains at 7–14. |
| Python AST with a BOM | `def` starts at column 1. | Convert AST UTF-8 offsets after Python's BOM and encoding detection, preserving the 1–2 range here. |
| Biome lint with a BOM | `==` at columns 29–31. The BOM occupies one code-point column. | Adjust for the leading BOM when normalizing to decoded text, producing 28–30 here. |
| Go declaration with a BOM | `func` starts at byte column 18. The BOM occupies three bytes. | Use the helper's byte offset to recover the character boundary, then exclude the BOM when counting UTF-16. The fixture starts at column 15. |
| File with a Python Latin-1 cookie and a non-UTF-8 byte | Python AST analysis succeeds and Ruff stdin exits 2. | Preserve each adapter's supported decoding. AST conversion can use its decoded source. |
| CPython 3.11 invalid f-string | The parser reports column 4 in synthesized expression text. CPython 3.12 through 3.15 report column 11 in the original line for this fixture. | Compare the parser's context to the guarded source before using a direct conversion. A synthesized range remains unconvertible under this design. |
| Go EOF after a final newline | A parse report gives line 2, columns 14–15 for a visible line of length 12. | A helper report would need the exact byte offset or an explicit EOF marker to map this case. Reject an unverifiable range in v2. |

Run `uv run --locked pytest -q tests/unit/test_diagnostic_position_boundaries.py`
to reproduce the v1 boundary behavior. Run
`uv run --locked pytest -q tests/unit/test_utf16_reports.py` to verify v2
conversion and error handling.
