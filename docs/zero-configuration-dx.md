# Proposed architecture: zero-configuration developer experience

Status: **proposal for maintainer review**. Related: [#133](https://github.com/Suthankan1/codalume/issues/133), [#136](https://github.com/Suthankan1/codalume/issues/136), [#137](https://github.com/Suthankan1/codalume/issues/137). This describes intended behavior, not features in alpha.3.

## Problem and intended journeys

The published wheel requires Python/uv and language-specific tools on PATH.
The [manual acceptance test](alpha3-manual-acceptance.md) exercised seven
formatters successfully, but required multiple installs and commands. The
product should hide incidental setup complexity without hiding trust decisions.

| Persona | First use | Returning use | Failure or limitation |
| --- | --- | --- | --- |
| Beginner/editor | Install extension, open trusted folder, analyze, approve needed downloads | Reuse verified cached tools, select finding, review fix | Clear action for missing/unsupported tool, no false clean report |
| CLI developer | Install standalone or Python package; invoke planned setup/analyze | Use interactive or explicit commands | Noninteractive mode never prompts or downloads implicitly |
| CI maintainer | Pin release and tool versions, explicitly prepare tools, run audit | Repeat pinned plan and consume machine output | Fail deterministically on missing capability or operational error |

## Architecture

Use the existing Python modular monolith. Editor (planned TypeScript extension),
smart CLI, and CI share the core engine, not separate language-analysis stacks.
The [VS Code architecture](vscode-architecture.md) maps editor actions to
the core and defines how the extension handles workspace trust and results.

    editor / smart CLI / explicit CI
                 |
       versioned command contracts
                 |
       discovery -> plan -> analysis -> diagnostics
                 |                       |
       tool resolver and cache     preview -> explicit apply
                 |
       native adapters via shared bounded runner

Keep the tool resolver behind a narrow interface; reuse existing capability
inventory, adapters, discovery, reporting, guarded writes and policy parsing.
No daemon, service, database or mandatory AI is needed for the first slice.

## Compatibility and planning

Current commands and their defaults are stable within this milestone unless
a separately reviewed compatibility decision explicitly changes them.

- `scan` discovers files; `doctor` is passive PATH availability, not a
  version guarantee or installer.
- `check`, `readability` and `audit` are read-only. Existing `audit`
  requires an explicit plan or opt-in scoped policy. Do not make it infer a
  plan or change isolated/native defaults; planned automatic analysis is additive.
- `format` and `fix` preview unless explicitly asked to write. Preserve existing
  supported platform boundaries (guarded writes on macOS/Linux in alpha.3).
- Preserve diagnostics JSON v1/v2, GitHub annotations and current 0/1/2
  semantics. Status 2 has no partial diagnostic stdout. New setup/progress
  use a [separate versioned protocol](setup-analysis-protocol.md).
- Detect only nonempty supported scopes; use bounded discovery. Existing
  repository policy and language configuration are reviewed inputs, not an
  authority to execute arbitrary commands or fetch artifacts.

## Managed tools

Resolve approved versions deterministically from compatible trusted local
tools or a verified private cache, subject to an explicit resolution policy.
A missing tool yields an actionable plan before downloading anything. Confirm
download size, license and platform support; request consent, verify integrity,
stage in a private directory, then atomically publish an immutable cache entry.
No global PATH/SDK/package-manager changes; no arbitrary user/repository URLs.
Record source, expected digest, version, OS/architecture and verification
provenance in an approved manifest. Use bounded downloads and extraction,
reject traversal/symlink escapes, and protect against concurrent installs,
partial artifacts and cache tampering. Offline mode never silently fetches.
Release packaging and Go helper artifacts need independent verification.
The [tool distribution matrix](tool-distribution-matrix.md) records candidate
targets, version baselines, and deferred licensing decisions.

| State | Meaning |
| --- | --- |
| Ready | Required tool resolved and compatibility established |
| Missing | Supported capability needs setup; no analysis claim |
| Unsupported | Platform or operation has no approved implementation |
| Skipped | Explicitly not analyzed, with reason; not clean |
| Failed | Attempted operation failed; show actionable error |

Distinguish completion of a plan from completeness of coverage. New analyze
contracts must specify how partial coverage is surfaced and mapped to exit
codes; never report an incomplete plan as clean.

## Review and apply

Read-only findings, formatting proposals and safe lint fixes are separate
from semantic suggestions. No automatic semantic edits. Show explanation,
source location and diff; require explicit apply or user-enabled format on
save. Revalidate source version/snapshot, filesystem paths and workspace
trust at apply time; do not overwrite unsaved editor buffers. Use existing
guarded-write rules, document partial failure semantics, and report actual
changed files. Do not claim formatting or lint fixes prove behavioral equivalence.

Editor integration uses bounded local processes and versioned JSON v2
coordinates. Handle cancellation, stale results, multi-root scoping and
accessibility; untrusted workspaces must not trigger automatic execution.
Native tools run with user permissions, not inside a Codalume sandbox.
No source upload or telemetry by default; setup downloads are explicit and
do not contain source code.

## Decisions and open questions

| Topic | Proposed constraint | Owner / issue |
| --- | --- | --- |
| Distribution | Evaluate platform-specific standalone packages before committing to a bundler | [#159](https://github.com/Suthankan1/codalume/issues/159) |
| License and runtime matrix | Review each artifact, toolchain, license and unsupported target | [#136](https://github.com/Suthankan1/codalume/issues/136) |
| Protocol and exit status | Agree versioned setup/progress/coverage/cancellation contract without changing existing schemas | [#137](https://github.com/Suthankan1/codalume/issues/137) |
| Cache and trust | Approve platform/cache layout and deterministic resolution before adapters consume it | [#138](https://github.com/Suthankan1/codalume/issues/138), [#142](https://github.com/Suthankan1/codalume/issues/142) |
| Editor | Decide bootstrap, runtime location, trust, process boundaries and support matrix | [#162](https://github.com/Suthankan1/codalume/issues/162) |
| Beta | Require independent security, fresh-machine and usability evidence | [#176](https://github.com/Suthankan1/codalume/issues/176) |

Target no required account, API key, manual PATH edits or manual native-tool
installation in verified editor environments. Measure time/clicks and
failure recovery with real first-time users rather than assuming a successful
developer demo is sufficient.
