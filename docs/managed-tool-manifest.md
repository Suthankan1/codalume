# Managed artifact manifest v1

Codalume ships a versioned manifest inside the installed Python package.
The offline loader accepts only that resource. Working directories and
repository policies cannot supply replacement URLs or digests.

Each tool has an exact release version, license expression, runtime
description and mapping from platform IDs to approved artifacts. Each
artifact has a name, HTTPS release asset URL, expected archive or raw
format, SHA-256 digest and exact byte size. The executable has a separate
pinned SHA-256 for validation after extraction and on cache reuse. Omitted platform entries carry
an explicit deferral reason in the tool record. Lookup and validation do
not download, extract or execute anything.

The first manifest pins official Ruff 0.17.6 and Biome 2.6.9 assets.
Artifact URLs must match the approved release host, repository, version,
platform and filename. Ruff digests agree with the pinned release
checksum list. Biome digests come from release asset metadata, with the
Linux x64 digest also pinned in [CI](../.github/workflows/ci.yml).
Artifact digests and sizes are expectations for later verification.
[Ruff release](https://github.com/astral-sh/ruff/releases/tag/0.17.6)
[Biome release](https://github.com/biomejs/biome/releases/tag/%40biomejs%2Fbiome%402.6.9)

Other tools retain their existing workflows while their managed
distributions are evaluated. See the
[distribution matrix](tool-distribution-matrix.md) for licenses,
runtime trade-offs and deferred targets. Download transport and redirect
validation are handled by the subsequent guarded download implementation.
