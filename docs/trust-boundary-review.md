# Managed tools and editor trust boundaries

This defensive review covers the merged zero-configuration implementation at
`208cdfa0c32ac70b2a32a59cba6d63742266be3c`. Its release evidence includes four
hosted standalone and installed VSIX profiles. Scope is local desktop use
with trusted native executables and private per-user cache storage.

## Trust decisions and evidence

| Boundary | Implemented control | Verification |
| --- | --- | --- |
| Workspace configuration and discovery | Use a bounded policy and supported operation identifiers. Git discovery disables prompts, lazy fetch and filesystem monitoring. Changed-file discovery disables repository-configured filters. Native Python and Biome editor improvements use their isolated modes. | Policy loader, Git selection and isolated tool tests. |
| Executable selection | Resolve trusted local paths outside the canonical workspace, or use the verified managed cache. The editor validates the packaged core tree against its manifest pin before execution. Processes use argument arrays. | Managed resolution tests and the three-platform editor core workflow. |
| Managed setup and networking | The checked-in manifest fixes versions, URLs, sizes, archive members and digests. Downloads require explicit approval and stay on approved HTTPS hosts. Offline setup, analysis and buffer formatting use local inputs. | Real fresh-machine setup and cache recovery on four native targets. [Onboarding verification](https://github.com/Suthankan1/codalume/actions/runs/47095139433) |
| Archives and cache generations | Validate transfer size and digest, constrain archive names and expanded size, verify install files before activation, and hold the cache lock across install and prune operations. A failed refresh preserves the previous verified generation. | Manifest, archive, cache install, cross-process lock and cache maintenance tests. |
| Workspace Trust and editor results | Verify workspace trust before core startup. Validate the result contract, keep paths in the selected workspace, and discard cancelled or outdated results. Formatting works on the selected editor buffer and leaves disk persistence to VS Code. | Installed VSIX fresh install, upgrade, Restricted Mode, analysis and uninstall on all four targets. [Hosted VSIX lifecycle verification](https://github.com/Suthankan1/codalume/actions/runs/47100947702) |
| Reviewed writes | Keep cancellation and confirmation separate from preview. Guarded apply checks the requested operation, current file identity, unchanged source bytes and exact proposed bytes. Unsupported platforms offer read-only previews. | Guarded core and editor controller tests, including same-content file replacement, dirty buffers and partial failure. |
| Distribution | Build from an exact revision, verify and package one platform core with its notices, validate the package inventory, hash the output, and retain evidence for review. | Native build, VSIX inventory and exact-byte verification. [Package workflow](https://github.com/Suthankan1/codalume/actions/runs/47100958212) |

## Residual limits and release decisions

- Native executables retain the invoking user's filesystem and network
  privileges. Use trusted tools and stable repositories. OS-level isolation
  is a separate control for environments that require it.
- POSIX tool cancellation supervises the child process group. Windows core
  and editor cancellation have different operating-system mechanisms.
  Processes that detach or intentionally outlive their leader are outside
  the guarantee. Captured output is checked during execution.
- Guarded replacements are atomic per file on supported filesystems. The
  review token protects the examined source and resulting content. Keep
  the workspace stable during a write. Multi-file partial failure requires
  a fresh preview, and platform-specific metadata has narrower guarantees.
- Candidate signatures and verified Actions artifacts provide review
  inputs. Production signing, notarization, the applicable publishing
  account, and maintainer consent are release gates. See the [standalone
  candidate](standalone-candidate.md) and [VS Code candidate](vscode-candidate.md)
  workflows for the platform details.

The locked `uv audit` checked 23 Python packages and the locked `npm audit`
checked the editor build dependencies. Both reported zero known findings.
The local suites passed 473 Python and 24 editor tests.

The verification found no confirmed critical or high-severity issue in the
listed controls. The release gate remains open for broader readiness and
usability evidence. Follow the [security policy](../SECURITY.md) if a potential
vulnerability appears during that work.
