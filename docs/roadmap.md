# Roadmap: zero-configuration developer experience

**Status: planned; open for contributor proposals.** The public alpha already has a
working explicit CLI; this roadmap makes the same local engine easier to install
and use. It does not promise delivery dates or universal platform support.

The goal is that beginners and everyday developers can install Codalume, open
a project, approve any necessary verified tool downloads, analyze and review
safe fixes without memorizing language-specific commands. Advanced CLI and
CI users retain explicit, deterministic control.

Read the [architecture proposal](zero-configuration-dx.md), [contributing
guide](../CONTRIBUTING.md) and [security policy](../SECURITY.md). Existing
installation and hosted archive checks [#130](https://github.com/Suthankan1/codalume/issues/130)
and [#132](https://github.com/Suthankan1/codalume/issues/132) remain separate work.

## How to pick an issue

Start with foundation issues, then follow dependency links. A prerequisite
must be merged or explicitly agreed with a maintainer. Comment with your
approach before starting; do not open competing implementations of claimed
work. P1 indicates the primary delivery path, P2 supporting work; P2 tasks
can still be required for the beta gate. Experience levels are guidance,
not a guarantee that an issue is unblocked. GitHub issue state is the source
of truth; the table does not duplicate completion status.

## Foundation

| Issue | Work | Dependencies | Suggested experience |
| --- | --- | --- | --- |
| [DX01 #133](https://github.com/Suthankan1/codalume/issues/133) | Document the zero-configuration developer experience and compatibility contracts | None | New contributor (after prerequisites) |
| [DX02 #134](https://github.com/Suthankan1/codalume/issues/134) | Add contributor onboarding and issue contribution guidelines | [#133](https://github.com/Suthankan1/codalume/issues/133) (DX01) | New contributor (after prerequisites) |
| [DX03 #135](https://github.com/Suthankan1/codalume/issues/135) | Turn Alpha 3 manual acceptance fixtures into reproducible regression coverage | [#133](https://github.com/Suthankan1/codalume/issues/133) (DX01) | intermediate |
| [DX04 #136](https://github.com/Suthankan1/codalume/issues/136) | Define tool distribution, licensing and platform support matrix | [#133](https://github.com/Suthankan1/codalume/issues/133) (DX01) | intermediate |
| [DX05 #137](https://github.com/Suthankan1/codalume/issues/137) | Define machine-readable setup, analysis progress and failure contracts | [#133](https://github.com/Suthankan1/codalume/issues/133) (DX01) | intermediate |

## Secure managed tools

| Issue | Work | Dependencies | Suggested experience |
| --- | --- | --- | --- |
| [TM01 #138](https://github.com/Suthankan1/codalume/issues/138) | Implement platform detection and managed tool cache layout | [#136](https://github.com/Suthankan1/codalume/issues/136) (DX04) | intermediate |
| [TM02 #139](https://github.com/Suthankan1/codalume/issues/139) | Add an approved pinned tool artifact manifest and validation | [#136](https://github.com/Suthankan1/codalume/issues/136) (DX04), [#138](https://github.com/Suthankan1/codalume/issues/138) (TM01) | intermediate |
| [TM03 #140](https://github.com/Suthankan1/codalume/issues/140) | Implement verified artifact download and safe extraction | [#138](https://github.com/Suthankan1/codalume/issues/138) (TM01), [#139](https://github.com/Suthankan1/codalume/issues/139) (TM02) | advanced |
| [TM04 #141](https://github.com/Suthankan1/codalume/issues/141) | Implement cache locking, concurrent installation and integrity checks | [#140](https://github.com/Suthankan1/codalume/issues/140) (TM03) | advanced |
| [TM05 #142](https://github.com/Suthankan1/codalume/issues/142) | Implement deterministic tool resolution and compatibility probing | [#139](https://github.com/Suthankan1/codalume/issues/139) (TM02), [#141](https://github.com/Suthankan1/codalume/issues/141) (TM04) | intermediate |
| [TM06 #143](https://github.com/Suthankan1/codalume/issues/143) | Support managed Ruff installation end to end | [#142](https://github.com/Suthankan1/codalume/issues/142) (TM05) | intermediate |
| [TM07 #144](https://github.com/Suthankan1/codalume/issues/144) | Support managed Biome installation for JavaScript and TypeScript | [#142](https://github.com/Suthankan1/codalume/issues/142) (TM05), [#143](https://github.com/Suthankan1/codalume/issues/143) (TM06) | intermediate |
| [TM08 #145](https://github.com/Suthankan1/codalume/issues/145) | Publish and resolve prebuilt Go readability helper artifacts | [#142](https://github.com/Suthankan1/codalume/issues/142) (TM05), [#136](https://github.com/Suthankan1/codalume/issues/136) (DX04) | intermediate |
| [TM09 #146](https://github.com/Suthankan1/codalume/issues/146) | Support gofmt with a compatible Go toolchain or managed upstream artifact | [#142](https://github.com/Suthankan1/codalume/issues/142) (TM05), [#136](https://github.com/Suthankan1/codalume/issues/136) (DX04) | intermediate |
| [TM10 #147](https://github.com/Suthankan1/codalume/issues/147) | Support Google Java Format with managed runtime resolution | [#142](https://github.com/Suthankan1/codalume/issues/142) (TM05), [#136](https://github.com/Suthankan1/codalume/issues/136) (DX04) | intermediate |
| [TM11 #148](https://github.com/Suthankan1/codalume/issues/148) | Support verified Terraform formatter setup within licensing constraints | [#142](https://github.com/Suthankan1/codalume/issues/142) (TM05), [#136](https://github.com/Suthankan1/codalume/issues/136) (DX04) | intermediate |
| [TM12 #149](https://github.com/Suthankan1/codalume/issues/149) | Support CSharpier with compatible managed .NET runtime resolution | [#142](https://github.com/Suthankan1/codalume/issues/142) (TM05), [#136](https://github.com/Suthankan1/codalume/issues/136) (DX04) | intermediate |
| [TM13 #150](https://github.com/Suthankan1/codalume/issues/150) | Expose project-scoped setup and readiness commands | [#142](https://github.com/Suthankan1/codalume/issues/142) (TM05), [#143](https://github.com/Suthankan1/codalume/issues/143) (TM06), [#137](https://github.com/Suthankan1/codalume/issues/137) (DX05) | intermediate |
| [TM14 #151](https://github.com/Suthankan1/codalume/issues/151) | Implement managed tool updates, cache inspection and safe cleanup | [#150](https://github.com/Suthankan1/codalume/issues/150) (TM13) | intermediate |

## Smart CLI

| Issue | Work | Dependencies | Suggested experience |
| --- | --- | --- | --- |
| [UX01 #152](https://github.com/Suthankan1/codalume/issues/152) | Implement automatic language and capability planning for analyze | [#137](https://github.com/Suthankan1/codalume/issues/137) (DX05), [#150](https://github.com/Suthankan1/codalume/issues/150) (TM13) | intermediate |
| [UX02 #153](https://github.com/Suthankan1/codalume/issues/153) | Implement unified analyze execution and concise human summary | [#152](https://github.com/Suthankan1/codalume/issues/152) (UX01) | intermediate |
| [UX03 #154](https://github.com/Suthankan1/codalume/issues/154) | Add a beginner-friendly interactive entry point | [#153](https://github.com/Suthankan1/codalume/issues/153) (UX02), [#150](https://github.com/Suthankan1/codalume/issues/150) (TM13) | intermediate |
| [UX04 #155](https://github.com/Suthankan1/codalume/issues/155) | Add explainable diagnostic titles and remediation guidance | [#153](https://github.com/Suthankan1/codalume/issues/153) (UX02) | New contributor (after prerequisites) |
| [UX05 #156](https://github.com/Suthankan1/codalume/issues/156) | Implement changed-file and current-file analysis scopes | [#152](https://github.com/Suthankan1/codalume/issues/152) (UX01), [#153](https://github.com/Suthankan1/codalume/issues/153) (UX02) | intermediate |
| [UX06 #157](https://github.com/Suthankan1/codalume/issues/157) | Add reviewable improvement plans and selective safe application | [#153](https://github.com/Suthankan1/codalume/issues/153) (UX02), [#137](https://github.com/Suthankan1/codalume/issues/137) (DX05) | advanced |
| [UX07 #158](https://github.com/Suthankan1/codalume/issues/158) | Add repository policy discovery and guided policy generation | [#152](https://github.com/Suthankan1/codalume/issues/152) (UX01), [#133](https://github.com/Suthankan1/codalume/issues/133) (DX01) | intermediate |

## Distribution

| Issue | Work | Dependencies | Suggested experience |
| --- | --- | --- | --- |
| [PK01 #159](https://github.com/Suthankan1/codalume/issues/159) | Evaluate standalone Codalume packaging on macOS, Windows and Linux | [#136](https://github.com/Suthankan1/codalume/issues/136) (DX04), [#137](https://github.com/Suthankan1/codalume/issues/137) (DX05) | advanced |
| [PK02 #160](https://github.com/Suthankan1/codalume/issues/160) | Build reproducible standalone release artifacts and verification pipeline | [#159](https://github.com/Suthankan1/codalume/issues/159) (PK01), [#145](https://github.com/Suthankan1/codalume/issues/145) (TM08) | advanced |
| [PK03 #161](https://github.com/Suthankan1/codalume/issues/161) | Prepare maintainable package distribution and installation documentation | [#160](https://github.com/Suthankan1/codalume/issues/160) (PK02), [#134](https://github.com/Suthankan1/codalume/issues/134) (DX02) | intermediate |

## VS Code extension

| Issue | Work | Dependencies | Suggested experience |
| --- | --- | --- | --- |
| [ED01 #162](https://github.com/Suthankan1/codalume/issues/162) | Define VS Code extension architecture and local process protocol | [#137](https://github.com/Suthankan1/codalume/issues/137) (DX05), [#159](https://github.com/Suthankan1/codalume/issues/159) (PK01), [#153](https://github.com/Suthankan1/codalume/issues/153) (UX02) | intermediate |
| [ED02 #163](https://github.com/Suthankan1/codalume/issues/163) | Scaffold VS Code extension with platform-aware core bootstrap | [#162](https://github.com/Suthankan1/codalume/issues/162) (ED01), [#160](https://github.com/Suthankan1/codalume/issues/160) (PK02) | intermediate |
| [ED03 #164](https://github.com/Suthankan1/codalume/issues/164) | Implement workspace trust and one-click project setup experience | [#163](https://github.com/Suthankan1/codalume/issues/163) (ED02), [#150](https://github.com/Suthankan1/codalume/issues/150) (TM13) | intermediate |
| [ED04 #165](https://github.com/Suthankan1/codalume/issues/165) | Implement Analyze Project and Problems panel diagnostics | [#163](https://github.com/Suthankan1/codalume/issues/163) (ED02), [#153](https://github.com/Suthankan1/codalume/issues/153) (UX02), [#164](https://github.com/Suthankan1/codalume/issues/164) (ED03) | intermediate |
| [ED05 #166](https://github.com/Suthankan1/codalume/issues/166) | Implement Codalume sidebar with accessible issue summaries and explanations | [#165](https://github.com/Suthankan1/codalume/issues/165) (ED04), [#155](https://github.com/Suthankan1/codalume/issues/155) (UX04) | intermediate |
| [ED06 #167](https://github.com/Suthankan1/codalume/issues/167) | Add diff preview and explicit selective safe fixes in the editor | [#165](https://github.com/Suthankan1/codalume/issues/165) (ED04), [#157](https://github.com/Suthankan1/codalume/issues/157) (UX06) | advanced |
| [ED07 #168](https://github.com/Suthankan1/codalume/issues/168) | Add current-file, changed-file and opt-in live analysis | [#165](https://github.com/Suthankan1/codalume/issues/165) (ED04), [#156](https://github.com/Suthankan1/codalume/issues/156) (UX05) | intermediate |
| [ED08 #169](https://github.com/Suthankan1/codalume/issues/169) | Add opt-in format on save and compatibility with existing formatters | [#167](https://github.com/Suthankan1/codalume/issues/167) (ED06), [#168](https://github.com/Suthankan1/codalume/issues/168) (ED07) | intermediate |
| [ED09 #170](https://github.com/Suthankan1/codalume/issues/170) | Package and validate VS Code extension for preview publication | [#164](https://github.com/Suthankan1/codalume/issues/164) (ED03), [#165](https://github.com/Suthankan1/codalume/issues/165) (ED04), [#166](https://github.com/Suthankan1/codalume/issues/166) (ED05), [#167](https://github.com/Suthankan1/codalume/issues/167) (ED06), [#160](https://github.com/Suthankan1/codalume/issues/160) (PK02) | advanced |

## Validation and release

| Issue | Work | Dependencies | Suggested experience |
| --- | --- | --- | --- |
| [QA01 #171](https://github.com/Suthankan1/codalume/issues/171) | Add fresh-machine and offline onboarding acceptance matrix | [#150](https://github.com/Suthankan1/codalume/issues/150) (TM13), [#144](https://github.com/Suthankan1/codalume/issues/144) (TM07), [#145](https://github.com/Suthankan1/codalume/issues/145) (TM08), [#146](https://github.com/Suthankan1/codalume/issues/146) (TM09), [#147](https://github.com/Suthankan1/codalume/issues/147) (TM10), [#148](https://github.com/Suthankan1/codalume/issues/148) (TM11), [#149](https://github.com/Suthankan1/codalume/issues/149) (TM12), [#160](https://github.com/Suthankan1/codalume/issues/160) (PK02) | advanced |
| [QA02 #172](https://github.com/Suthankan1/codalume/issues/172) | Benchmark analysis and setup on representative real repositories | [#153](https://github.com/Suthankan1/codalume/issues/153) (UX02), [#156](https://github.com/Suthankan1/codalume/issues/156) (UX05), [#150](https://github.com/Suthankan1/codalume/issues/150) (TM13) | intermediate |
| [QA03 #173](https://github.com/Suthankan1/codalume/issues/173) | Conduct tool-manager and editor trust-boundary security review | [#151](https://github.com/Suthankan1/codalume/issues/151) (TM14), [#167](https://github.com/Suthankan1/codalume/issues/167) (ED06), [#170](https://github.com/Suthankan1/codalume/issues/170) (ED09) | advanced |
| [QA04 #174](https://github.com/Suthankan1/codalume/issues/174) | Run beginner usability study and publish onboarding improvements | [#170](https://github.com/Suthankan1/codalume/issues/170) (ED09), [#171](https://github.com/Suthankan1/codalume/issues/171) (QA01) | intermediate |
| [QA05 #175](https://github.com/Suthankan1/codalume/issues/175) | Add CI onboarding examples and reproducible automation workflow | [#153](https://github.com/Suthankan1/codalume/issues/153) (UX02), [#158](https://github.com/Suthankan1/codalume/issues/158) (UX07), [#161](https://github.com/Suthankan1/codalume/issues/161) (PK03) | New contributor (after prerequisites) |
| [QA06 #176](https://github.com/Suthankan1/codalume/issues/176) | Perform zero-configuration beta readiness review | [#171](https://github.com/Suthankan1/codalume/issues/171) (QA01), [#172](https://github.com/Suthankan1/codalume/issues/172) (QA02), [#173](https://github.com/Suthankan1/codalume/issues/173) (QA03), [#174](https://github.com/Suthankan1/codalume/issues/174) (QA04), [#175](https://github.com/Suthankan1/codalume/issues/175) (QA05) | intermediate |

## Release gates

The beta target is a verified fresh-machine flow, zero manual native-tool
installation on supported setups, no manual PATH edits for editor users,
clear offline/unsupported states, and no source writes without explicit
intent. Run security and usability gates before making readiness claims.
Do not promise marketplace availability or Windows write support before the
relevant evidence exists.

No mandatory AI, telemetry, cloud service, accounts, semantic refactoring,
or new languages are part of this milestone.
