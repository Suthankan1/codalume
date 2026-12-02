# JavaScript and TypeScript structural readability feasibility

## Reproduce

Put the verified Biome 2.6.9 executable on PATH and run the bounded probe.
It creates synthetic snapshots and a standalone configuration in a private
temporary workspace.

```sh
uv sync --locked --all-groups
uv run --locked python scripts/probe_biome_complexity.py
```

On arm64 macOS, Biome reported cognitive complexity 3 for two nested
conditionals in each of JavaScript, JSX, TypeScript, and TSX. The probe
turns recommended rules off and explicitly enables the complexity rule
as an error. With limit 2, Biome exited 1 and emitted exactly one diagnostic
per snapshot. With limit 3, it exited 0 and emitted an empty report.
Each finding named the rule and pointed to the function name at line 1,
columns 29–35 in the fixture. That line puts a tab and an astral character
before the accented name. Snapshot bytes stayed identical. [Biome rule
reference](https://biomejs.dev/linter/rules/no-excessive-cognitive-complexity/javascript/)

## Options

| Approach | Dependencies and syntax | Reporting and trust boundary |
| --- | --- | --- |
| Explicit isolated Biome complexity rule | Reuses Biome 2.6.9 already supported by isolated lint. The probe parsed JS, JSX, TS and TSX. | Uses a single staged file and generated minimal config. The pinned JSON reporter supplies severity and locations plus a message describing the score and threshold. |
| Optional TypeScript parser helper | Needs a Node runtime and a separately maintained, pinned TypeScript dependency. The compiler API exposes an AST and source positions. | An offline design would parse a single input string, avoid program and module resolution, and define a versioned helper report, syntax-diagnostic handling, and coordinate conversion. This option was evaluated from the API contract. [TypeScript compiler API examples](https://github.com/microsoft/TypeScript/wiki/Using-the-Compiler-API) |

## Decision

Recommend an opt-in Biome complexity rule for the initial implementation.
Keep Biome's native diagnostic identifier and score explanation. Cognitive
complexity counts more than simple nesting and should keep its own name and
threshold. The probe establishes isolated parsing and structured positions.
Any production change should retain pinned version checks, size and output
limits, snapshot immutability, and the existing user-visible coordinate
conventions across all four syntax variants. The verified product continues
to expose its existing isolated lint defaults.
