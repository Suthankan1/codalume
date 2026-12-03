# Alpha.3 manual acceptance record

On December 3, 2026 the maintainer tested the published
[v0.1.0-alpha.3](https://github.com/Suthankan1/codalume/releases/tag/v0.1.0-alpha.3)
wheel (package version `0.1.0a3`) on Apple Silicon macOS with a disposable
synthetic mixed-language repository. This is a record of the reported terminal
results, not a new CI run or independent source-code audit.

| Area | Observed result |
| --- | --- |
| Release artifacts | Wheel and sdist matched published SHA-256; wheel installed with uv |
| Tools | Ruff 0.17.6, Go 1.26.0, Google Java Format 2.0.0, Biome 2.6.9, Terraform 1.16.3, CSharpier 1.4.2; Go helper built from release tag |
| Discovery | 30 supported source files; seven languages; generated paths excluded; spaces and Tamil filename discovered |
| Formatting | 24 proposals across seven languages; all preview exits 1; all write exits 0; second preview all 0 |
| Python lint | Native 8 findings; isolated 12 findings; after native safe fix 2 remaining |
| JS/TS lint | Three findings each, isolated mode |
| Readability | Python and Go three findings each; JS/TS complexity 30 against limit 5 |
| Unified audit | 30 findings (12 Python lint, 18 non-Python formatting); text and JSON v2 |
| Reports | JSON v1/v2 and GitHub annotation text generated; actual GitHub UI not exercised |
| Safe fixes | Three files updated, four unused imports removed; repeated preview returned 0 |
| Source writes | 24 files changed in disposable Git repo; diff check clean; no excluded tracked file changes observed |
| Invalid syntax | All seven formatter commands exited 2; Python/Go/JS parser diagnostics exited 1 |
| Empty / missing scope | Empty scan/check exited 0; missing path exited 2 |
| Unicode ranges | JSON v1 to UTF-16 v2 column shift: Python 18–30 to 19–31, JS 57–60 to 58–61, TS 64–67 to 65–68 |

No confirmed functional defect was observed in these cases. The test did not
establish production reliability, exhaustive filesystem/race safety, ignored
file byte preservation, Windows write support, real-world performance,
policy-file workflows, or live editor integration. The UTF-16 observations
are limited to tested fixtures.

The main product issue was onboarding friction: installing native dependencies
and memorizing command flags required too much manual work. See the
[zero-configuration roadmap](roadmap.md). Reproducible regression coverage
for the gaps in this manual test is tracked in [#135](https://github.com/Suthankan1/codalume/issues/135).
