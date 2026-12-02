# Opt-in UTF-16 diagnostic report design

The existing [diagnostic contract](diagnostic-coordinates.md) preserves each
tool's column units. Editors that use UTF-16 need a consistent coordinate
system. The proposed `--format json-v2` would explicitly select a report
with UTF-16 columns. Continue to use JSON v1 for `--format json` and the
existing columns for text and GitHub annotations.

## Output contract

The [proposed fixture](examples/diagnostics-v2-proposed.json) keeps the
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
13–18. The equivalent UTF-16 range is 14–19. Keep syntax errors separate
from AST offsets and verify other parser cases before implementing.

For Python source, resolve the BOM or encoding cookie with
`tokenize.detect_encoding` when recovering decoded text. AST byte
coordinates then refer to the UTF-8 representation of that text.
Verify native Python adapter decoding separately. For Go and Biome,
verify UTF-8, BOM, and line-ending handling against the pinned tools.
Decode strictly for conversion, preserve physical line numbering, and
exclude line terminators from column calculations. [Python tokenizer
encoding detection](https://docs.python.org/3/library/tokenize.html#tokenize.detect_encoding)

Allow an empty final line where the producer reports EOF. Reject out-of-
range positions, byte offsets inside a multibyte character, and end
positions before the start. Treat a conversion failure as status 2 and
emit no partial report. Existing one-column warnings at ASCII declaration
starts can preserve that one-character range.

## Resource limits and compatibility

Conversion should inspect only the diagnostic lines and reuse decoded
prefixes when multiple findings share a line. Keep maps or temporary
decoded text attached to one bounded snapshot. Ruff's concurrent path
can normalize within its existing worker window so it does not accumulate
a repository-wide source cache. Keep the existing source-byte and
diagnostic budgets, and decline to reopen a file to recover coordinates.

Before implementation, verify ranges around EOF, CRLF, encoding cookies,
UTF-8 BOMs, parser-specific fallback spans, and any cross-platform
differences. The design fixture does not add a public output mode.
