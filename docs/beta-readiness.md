# Zero-configuration beta readiness

**Decision for this candidate: hold beta promotion.** The technical checks
below support continued preview testing. The participant evidence required by
[#174](https://github.com/Suthankan1/codalume/issues/174) is pending. This
review tracks [#176](https://github.com/Suthankan1/codalume/issues/176).

## Candidate under review

The hosted standalone and VSIX candidates were built from
`208cdfa0c32ac70b2a32a59cba6d63742266be3c`. Use the archive and SHA-256
sidecar from the same job. The [exact candidate run](https://github.com/Suthankan1/codalume/actions/runs/47101624000)
retained a standalone bundle, an inspected VSIX, and editor smoke evidence
for each target. The later [main CI run](https://github.com/Suthankan1/codalume/actions/runs/47102479820)
validated source `5693a4abcfa8e9886446d7bf71cb80b8d12b6fa9` after the
security review and study materials merged. Keep those revisions distinct
when recording results.

| Desktop host | Standalone candidate | VSIX target | Guarded CLI apply and editor review apply |
| --- | --- | --- | --- |
| Linux x64, glibc | `linux-x64` | `linux-x64` | Available |
| Linux arm64, glibc | `linux-arm64` | `linux-arm64` | Available |
| macOS arm64 | `macos-arm64` | `darwin-arm64` | Available |
| Windows x64 | `windows-x64` | `win32-x64` | Preview available |

The installed editor smoke exercised VS Code 1.149.0 on these targets. Its
trusted fixture returned a built-in readability finding with partial coverage
before Ruff setup. Restricted Mode blocked the native core. Use the
[standalone](standalone-candidate.md) and [VSIX](vscode-candidate.md) guides
for the archive verification and signing procedures.

## Review gates

| Gate | Status | Evidence |
| --- | --- | --- |
| Fresh-machine and offline onboarding | Verified | [Four-target onboarding run](https://github.com/Suthankan1/codalume/actions/runs/47095139433) covered approved setup, offline reuse, corruption recovery, and unchanged fixture files. |
| Representative repository performance | Verified for the measured configuration | [Click and Django benchmark](repository-analysis-benchmark.md) records revisions, scope, medians, and cancellation. |
| Tool-manager and editor trust boundaries | Reviewed | [Defensive review](trust-boundary-review.md) and its [exact-main CI](https://github.com/Suthankan1/codalume/actions/runs/47102479820). The review found no confirmed critical or high issue in the examined controls. |
| CI onboarding | Verified | [Noninteractive onboarding run](https://github.com/Suthankan1/codalume/actions/runs/47095230940) exercised exact annotations, partial coverage, and the three exit classes. |
| Installed editor and package integrity | Verified for preview | [Four-target candidate run](https://github.com/Suthankan1/codalume/actions/runs/47101624000) covered archive integrity, install, upgrade from a synthetic version, Restricted Mode, analysis, and uninstall. |
| Beginner and experienced developer study | Blocked | The [study protocol and fixture](onboarding-usability-study.md) are ready. Consented participant sessions, observed friction, and subsequent usability verification are outstanding. The automated fixtures establish no human completion or click counts. |
| Production signing and publication | Pending maintainer approval | Qualify the signed bytes on the target platforms and rerun the promotion checks before publishing. macOS requires the approved Developer ID and notarization. Windows requires an approved timestamped Authenticode signature. |

## Terminal rehearsal

On December 3, 2026, a macOS arm64 rebuild of the candidate revision passed
native startup, archive and manifest verification, and child cancellation.
A matching local VSIX rebuild passed package inventory and checksum
verification. The hosted run provides the separate installed-editor evidence.

| Local rebuild | SHA-256 |
| --- | --- |
| Standalone ZIP | `82b239035e3da918a717457f1e5fbc485ebf0c329d908478582b4ddcc317dbc3` |
| VSIX | `8e4d3dc03c3df8a091faf183a1f0a85b6655650f29694cc2306fcabc62db7ad4` |

The standalone test used the study fixture with a private empty tool cache
and an empty tool PATH. Initial analysis reported `PY002` alongside missing
Ruff coverage. Setup without consent left the cache empty. Approved Ruff
setup and offline reuse succeeded, then full Python analysis reported `F401`
and `PY002`. Preview preserved source bytes, apply rejected a same-byte file
replacement, and a fresh review applied exactly the reviewed bytes. The
next analysis retained `PY002` and cleared `F401`. These are scripted results.

The rollback rehearsal replaced a wheel built from the candidate with the
published Alpha 3 wheel in a disposable Python 3.13 environment. The public
wheel matched its published SHA-256 and scanned the fixture after
reinstallation. Both wheels report `0.1.0a3`, so verify the distribution
checksum rather than relying on the version string alone.

## Draft release notes

- Plan project setup from the detected languages, approve the pinned tool
  downloads, and reuse verified cached tools offline. A new setup may need
  network access and explicit consent. Incomplete checks appear as partial
  coverage.
- Analyze a whole project, current file, or Git working-tree changes in a
  trusted desktop VS Code workspace. The native Explorer summary reports
  check coverage and navigable findings. Saved-file analysis and Python
  format-on-save require opt-in.
- Preview Python lint fixes or formatting as an editor diff. Guarded apply
  checks the reviewed operation and source identity before a write on
  supported filesystems. Windows supports the read-only preview workflow.
- Terraform and CSharpier require compatible local tools. Managed downloads
  cover pinned Ruff, Biome, gofmt, native Google Java Format, and the optional
  Codalume Go readability helper on their qualified targets. Browser and
  remote workspaces, Cursor, macOS x64, Windows arm64, and musl Linux are
  outside the verified desktop candidate matrix.

## Maintainer rollback procedure

1. Suspend promotion and record the affected artifact, SHA-256, platform, and
   symptom. Preserve the candidate and verification evidence for diagnosis.
2. Reinstall the last verified compatible VSIX from its saved archive and
   checksum, or uninstall Codalume if there is no approved prior VSIX. For
   the Python CLI, use the last verified wheel following the
   [alpha release instructions](release.md). For a standalone installation,
   verify and restore the prior approved platform bundle as a unit.
3. Keep project changes and the per-user tool cache intact. Review or revert
   any undesirable source edit separately using the project's own history.
   A fresh preview is required before retrying a partially applied change.
4. In a disposable profile or checkout, verify startup and first analysis
   after restoration. Check that diagnostics and coverage still describe the
   restored configuration. Reopen promotion only after the regression fix
   and the applicable gates are verified again.
