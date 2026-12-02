# Biome lint feasibility

Tested with Biome 2.6.9 on arm64 macOS. The opt-in probe uses Codalume's
bounded tool runner and disposable synthetic files. Run it with that
Biome build on PATH.

```sh
uv sync --locked --all-groups
uv run --locked python scripts/probe_biome_lint.py
```

## Observations

| Invocation | Result on Biome 2.6.9 |
| --- | --- |
| `lint --stdin-file-path` with clean and changed snapshots | Both return 1, echo the source bytes, and ask for `--write` on stderr. The JSON reporter and reporter-file flags produce no structured report in this mode. |
| Stdin filename excluded by native settings | Returns 0 and echoes the supplied bytes. |
| Direct file argument under native configuration | Returns JSON and honors the configured rule. Biome reads the named file from disk. |
| Direct file argument for a private snapshot with minimal config | Returns structured rule errors for JavaScript, TypeScript, and TSX. Locations refer to the staged filename and use positive line and column values. |
| Warning-only JSON | Returns 0 with warning diagnostics. Two findings appeared with `--max-diagnostics=1`, so the display limit did not bound the JSON output. |
| Invalid configuration | Returns 1 with empty stdout and an error on stderr. |

The staged JavaScript case includes Unicode before the reported location.
The reporter's coordinates matched the decoded character positions on this
fixture. An explicit file-size override accepted a clean input above
Biome's default 1 MiB. Before reporting results, Codalume would still need
to enforce its 8 MiB source limit and the existing subprocess and report
budgets. The JSON reporter is experimental even between patch versions.
[Biome CLI reference](https://biomejs.dev/reference/cli/#biome-lint)

## Decision

Start with opt-in isolated lint using an exact Biome version. The adapter
can read one guarded source snapshot and lint a temporary copy with its
file extension and an explicit minimal configuration. Keep the workspace
outside the selected project. Keep the Codalume-relative original path
for reporting and validate Biome's reported location against the staged
filename. Discard the raw tool report once the normalized diagnostics
have been collected.

Native lint would need a structured snapshot reporter and a way to honor
repository configuration without activating scripts or plugins. Direct
file invocation uses live source and cannot supply Codalume's guarded
read or per-file byte limit. Mirroring a native project would also need to
reproduce its config inheritance, paths, exclusions, and plugin
resolution. The proposed isolated mode leaves those settings out and
keeps normal Codalume discovery and Git exclusions.
[Biome configuration reference](https://biomejs.dev/reference/configuration/#plugins)

A production implementation should:

- Require Biome 2.6.9 for this reporter contract. Use the existing deadline
  and stdout and stderr limits. Treat malformed reports, omitted findings,
  and diagnostics for another path as operational errors.
- Normalize rule, message, severity, and locations into diagnostics schema
  version 1. Handle warning-only native status 0 as findings. Recognize a
  valid source parse failure separately from an operational failure.
- Keep lint explicit and isolated. Return an actionable error for requests
  to lint with native configuration. Cover JavaScript and TypeScript
  extensions, malformed output, and scratch cleanup with regression tests.
- Leave source files unchanged and avoid tool flags that apply fixes,
  start a daemon, or load a project plugin.

## Native configuration follow-up

Run the second bounded probe with Biome 2.6.9 on PATH.

```sh
uv run --locked python scripts/probe_biome_native_lint.py
```

The disposable tree used a root configuration, a nested configuration
extending the root, and a root exclusion. The root disabled the equality
rule, so `root.js` exited 0 with no diagnostics. The nested config enabled
the rule, so `nested/source.js` exited 1 with an equality warning at error
severity. The inherited exclusion kept `nested/excluded.js` out of that
report. With `--no-errors-on-unmatched`, the excluded path exited 0 with an
empty diagnostic list.

Providing different bytes via stdin for the nested file yielded those
supplied bytes on stdout, despite the JSON reporter option. In the same
tree, a deliberately missing plugin declaration triggered path resolution
and failed. No plugin was present or executed. All fixture sources retained
their original bytes. The [native configuration
reference](https://biomejs.dev/reference/configuration/) also describes
plugin and relative or package-backed configuration resolution.

The earlier warning-only fixture showed that Biome's display cap did not
bound JSON. Keep Codalume's subprocess capture and diagnostic limits even
if a future native mode can provide structured snapshot reports.

Keep native-config lint deferred. Direct-file lint can honor nested
settings, but delegates source reads to Biome and triggers native plugin
resolution. Stdin preserves the supplied snapshot but lacks a structured
report in this version. Revisit native mode when upstream supports both
structured snapshot reporting and a way to apply audited configuration
without loading plugins or resolving external project code.
The current isolated mode already keeps temporary sources and its generated
configuration outside the repository.
