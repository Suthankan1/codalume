# VS Code extension architecture

The first extension targets local VS Code Desktop on the OS and architecture
combinations qualified by the standalone release pipeline. A TypeScript Node.js
extension host owns commands, workspace state, and UI. The bundled Python CLI
owns discovery, tool setup, diagnostics, and guarded source operations.

Use a Node `main` entry and disable virtual workspaces. Gate each command on
workspace trust and a local `file` workspace folder. Check for a remote session
even when the extension host itself is running locally. Browser, SSH, WSL,
container, and other remote sessions are unsupported for the first preview.
In Restricted Mode show why trust is needed without starting the core, reading
project source, or offering setup. Recheck trust when a command is invoked.
[VS Code extension host](https://code.visualstudio.com/api/advanced-topics/extension-host) · [Workspace Trust](https://code.visualstudio.com/api/extension-guides/workspace-trust)

## Core selection and invocation

Choose a platform entry from a version and digest pinned by the extension.
Resolve the executable only from the matching bundled resource or a verified
bundle in extension-owned storage. Verify a downloaded archive before extraction,
validate its paths and file kinds, and verify the installed bundle before use.
The host never reads a workspace setting for the executable, searches a workspace
for executables, or falls back to PATH. Keep validated installations outside the
project. A development build can point its test harness at a local candidate.

Probe the absolute executable with `--version`. Validate the supported version
and the machine schema on the first request. Report an unavailable bundle,
unsupported platform, or incompatible version independently of source findings.
Installing or updating a downloadable core needs an explicit user action with
the pinned release source and size shown before transfer. Routine analysis uses
an already installed bundle and does not download.

Start the core with Node `spawn(executable, args, options)` using an argument
array, `shell: false`, a validated absolute working directory, and closed stdin.
Use a minimal environment allowed by the core's platform integration tests.
Exclude editor task environment overrides, project-defined executable paths,
Python injection variables, and extension secrets. Use pipes with an output
limit and a deadline per operation. Keep raw subprocess logs and source text out
of user notifications and telemetry. There is no source upload or telemetry
service. [Node child process API](https://nodejs.org/api/child_process.html)

## Command mapping

Pass the selected absolute folder as `ROOT`. Each command runs within a single
workspace folder. An active document can select its folder. If a multi-root
request has no active folder, ask the user to choose a folder. Keep results and
job state by workspace folder and never apply results to another folder.

| Editor action | Arguments after the core executable | Behavior |
| --- | --- | --- |
| Check setup readiness | `status ROOT --format=json-v1` | Passive readiness and available pinned sizes. |
| Preview setup | `setup ROOT --format=json-v1` | A machine-mode request without consent returns a plan and never downloads. |
| Approve tool setup | `setup ROOT --tool TOOL --yes --format=json-v1` | Run once per explicitly approved tool from the pinned plan. Offline mode uses `--offline` without `--yes`. |
| Review analysis scope | `analyze ROOT --plan --format=json-v1` | The status envelope includes `extensions.plan`. The same `--policy` option is available when users select a shared plan. |
| Analyze Project | `analyze ROOT --format=json-v1` | Publish verified diagnostic v2 entries and display coverage in the editor. |
| Review or apply selected changes | Planned under [#157](https://github.com/Suthankan1/codalume/issues/157) and [#167](https://github.com/Suthankan1/codalume/issues/167) | Reuse the core's guarded preview and apply services after acceptance. Do not write through the editor as a substitute for core validation. |
| Current-file and changed-file analysis | Planned editor wiring under [#168](https://github.com/Suthankan1/codalume/issues/168) | Reuse the core's scoped analysis, with unsaved or stale results handled by the host. |

Show download consent for the exact tool plan. Aggregate the approved tools,
then pass only explicit `--tool` names from the pinned plan so a changed
workspace does not expand consent. Treat missing or unsupported tool and platform
states as actionable coverage messages. Keep setup authorization independent of
permission to modify sources.

## Results and lifecycle

Use the [setup and analysis v1 envelope](setup-analysis-protocol.md). Current
commands emit one terminal result at sequence 0. The reader can consume future
progress events with the same request ID and contiguous sequence numbers. A
different schema version gets an explicit compatibility error. A missing,
oversized, malformed, or mismatched terminal record is an interrupted or failed
request. Process status 2 can carry a valid partial result. Validate the result
and coverage before assigning a user-visible outcome. Never infer a clean result
from an empty or truncated report.

The analysis result embeds the [diagnostic v2 contract](examples/diagnostics-v2.json)
with 1-based UTF-16 columns. Convert to zero-based VS Code ranges and retain the
raw rule codes. Validate the coordinate range and resolve relative paths to the
selected folder, rejecting absolute paths, traversal, and resolved paths outside
that folder. Reject stale output if the folder was removed, a newer run superseded
it, or an affected open buffer changed. Preserve findings from completed scopes
when coverage is partial and show which scopes were missed. Use saved files for
analysis, and ask users to save an affected dirty buffer before refreshing results.

Track active requests by folder and operation. Disable competing source writes.
Cancellation, workspace closure, deactivation, and timeouts invalidate the request
before process termination. Signal the child, allow a bounded exit interval, and
then terminate the job using platform-appropriate process-tree cleanup. A handled
cancelled result may update status but never publishes stale diagnostics. Verify
native descendants exit on each supported platform before enabling cancellation
in the extension preview. A missing final envelope is an interrupted operation.

## Verification before preview

A macOS arm64 one-folder candidate built with CPython 3.11 was exercised with
an empty PATH, an empty home cache, and a Unicode-named Python file. `--version`
identified the candidate. Readiness, setup preview, selected offline setup, and
analysis preview emitted blocked terminal results. Analysis emitted a partial
terminal result with a Python readability finding and UTF-16 coordinates.
All five result envelopes validated, and source and cache contents stayed
unchanged.

- Validate protocol fixtures and child-process behavior with a bundled core and
  an empty PATH. Include pure JSON stdout, UTF-16 ranges, partial and failed coverage,
  unknown versions, malformed frames, output limits, and cancellation mid-operation.
- Test VS Code Desktop end to end in local trusted, Restricted Mode, multi-root,
  and unsupported sessions. Include no-core errors, failed setup, offline reuse,
  Unicode paths, dirty buffers, superseded runs, and folder closure during analysis.
- Run packaging and fresh-machine smoke cases on each qualified target. Verify
  setup keeps workspace source bytes unchanged and that opening a workspace alone
  neither starts a download nor alters source files.
