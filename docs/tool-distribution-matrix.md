# Managed tool distribution and compatibility

This design records the first managed-tool targets for [#136](https://github.com/Suthankan1/codalume/issues/136). Alpha 3 continues to use its documented local tool integrations. Eligibility below describes the proposed implementation scope. Each enabled target needs a verified manifest entry and operating-system smoke evidence before shipping.

## Target decisions

| Tool | Linux x64 | Linux arm64 | macOS x64 | macOS arm64 | Windows x64 | Windows arm64 |
| --- | --- | --- | --- | --- | --- | --- |
| Ruff | Direct | Direct | Direct | Direct | Direct | Direct |
| Biome | Direct | Direct | Direct | Direct | Direct | Direct |
| gofmt | Local | Local | Local | Local | Local | Local |
| Go readability helper | Source | Source | Source | Source | Source | Source |
| Google Java Format | Direct | Direct | Local | Direct | Direct | Local |
| Terraform | Local | Local | Local | Local | Local | Local |
| CSharpier | Local | Local | Local | Local | Local | Local |

**Direct** is an upstream asset candidate for explicit managed acquisition.
**Local** defers managed acquisition and retains the documented local-tool
path where a compatible executable exists. **Source** defers prebuilt
acquisition and retains the offline build from the matching Codalume source
archive with a local Go SDK. Linux targets in this table use glibc. Alpine
and other musl targets, other architectures, and other operating systems
are deferred for the first managed manifest. Detection must distinguish a
deferred managed target from a missing executable on a supported target.

## Versions and artifact evidence

A baseline is the initial version to qualify, or an exact CI pin where
available. Treat the baseline as the initial managed minimum and maximum
until other versions pass the same adapter and artifact checks. Local tool
compatibility still follows the current adapter contract.

| Tool | Baseline and artifact | Verification provenance |
| --- | --- | --- |
| Ruff | 0.17.6, standalone `ruff-{target}` archives for Apple Darwin, Linux GNU and Windows MSVC | Compare per-archive SHA-256 sidecars and record each chosen digest in the reviewed manifest. The wheel lock is separate from the standalone archives. [Pinned release](https://github.com/astral-sh/ruff/releases/tag/0.17.6) |
| Biome | 2.6.9, standalone `biome-{platform}-{arch}` with `.exe` on Windows | Use the release asset SHA-256 metadata and reviewed manifest. The existing Linux x64 pin verifies the byte stream before running it. The isolated JSON reporter contract is version-specific. [Pinned release](https://github.com/biomejs/biome/releases/tag/%40biomejs%2Fbiome%402.6.9) |
| gofmt | Go 1.26.0 is the current CI baseline. Go publishes `gofmt` inside each matching SDK archive | Use the official archive SHA-256. Qualify the toolchain identified alongside `gofmt` because `gofmt` has no version flag. [Go archives](https://go.dev/dl/) |
| Go readability helper | Helper built from the same Codalume release with Go 1.26.0 as the verified build baseline | Verify the Codalume source archive against its release SHA-256. Qualify future prebuilt helpers against the requested JSON protocol and attach platform digests and build provenance. [Source workflow](go-helper-distribution.md) |
| Google Java Format | 2.0.0. Native upstream assets exist for Linux x64 and arm64, macOS arm64, and Windows x64. The all-deps JAR is a separate distribution path | Use the release asset SHA-256 metadata and review bundled Java/GraalVM notices before use. Linux x64 already has a CI digest. [Pinned release and artifacts](https://github.com/google/google-java-format/releases/tag/v2.0.0) |
| Terraform | 1.16.3 local/CI baseline. Official platform ZIPs are candidates pending licensing review | Verify the official signed SHA256SUMS with an independently trusted HashiCorp key before pinning any selected digest. CI pins the Linux x64 ZIP for testing. [Pinned checksums and artifacts](https://releases.hashicorp.com/terraform/1.16.3/) |
| CSharpier | 1.4.2 local/CI baseline. The NuGet `DotnetTool` package includes `net10.0` and `net11.0` tool targets | Pin the package digest separately from whichever .NET SDK or runtime is selected. The existing CI pin covers the exact package and uses a local NuGet source for installation. [Package metadata](https://www.nuget.org/packages/CSharpier/1.4.2) |

Exact Linux x64 formatter digests and qualification commands are in the
[CI workflow](../.github/workflows/ci.yml). An upstream digest published in
the same channel as an artifact is useful for integrity checking. Release
promotion must independently review the source, name, version, target,
notices, and selected digest. The manifest is the expected digest at use
time. An absent digest or unknown target prevents managed acquisition.

## Runtime and redistribution decisions

- **Ruff and Biome.** The standalone executables remove Python packaging and
  Node.js dependencies from their acquisition paths. Use direct upstream
  downloads for the first slice. Defer bundling until the release review
  confirms applicable dependency notices for the shipped files. [Ruff MIT
  license](https://github.com/astral-sh/ruff/blob/0.17.6/LICENSE)
  [Biome MIT license](https://github.com/biomejs/biome/blob/%40biomejs%2Fbiome%402.6.9/LICENSE-MIT)
  [Biome Apache license](https://github.com/biomejs/biome/blob/%40biomejs%2Fbiome%402.6.9/LICENSE-APACHE)
- **Go.** Prefer a compatible local `gofmt` to pulling a complete SDK solely
  for formatting. Review a private, verified direct SDK archive or an
  upstream-approved standalone path separately. The source-built Go helper
  uses the standard library and can run without an installed Go SDK after
  compilation. Prebuilt helper release assets are deferred to [#145](https://github.com/Suthankan1/codalume/issues/145).
  Codalume's Apache-2.0 license and applicable Go BSD notices need to
  accompany any approved redistribution. [Go license](https://go.dev/LICENSE)
- **Google Java Format.** Prefer an available native executable to avoid
  managing a JDK per installation. The 2.0.0 JAR requires a JDK of at least
  Java 21. A single JAR with a compatible local JDK is a possible fallback
  behind a separately reviewed launcher. Defer managed JDK acquisition and
  any redistribution. The formatter's source license does not settle all
  notices for a native executable with an embedded runtime. [Pinned README](https://github.com/google/google-java-format/blob/v2.0.0/README.md)
  [Pinned license](https://github.com/google/google-java-format/blob/v2.0.0/LICENSE)
- **Terraform.** Keep existing local executable support. Defer user-initiated
  managed downloads and bundling while a maintainer reviews the pinned
  Business Source License, Additional Use Grant, and notices. CI testing
  with the upstream ZIP does not decide the licensing of future distribution
  channels. [Pinned license](https://github.com/hashicorp/terraform/blob/v1.16.3/LICENSE)
  [Upstream licensing guidance](https://www.hashicorp.com/en/bsl)
- **CSharpier.** Retain local use with deterministic runtime checks added
  when the managed adapter is built. The pinned NuGet package identifies
  MIT as its license. Provisioning the tool through `dotnet tool install`
  needs a compatible SDK, and executing the resulting tool needs a compatible
  runtime. Qualify .NET 10 first and test .NET 11 independently. Defer runtime
  bundling and SDK acquisition pending a target and notice review. [CSharpier
  installation](https://csharpier.com/docs/Installation)
  [.NET distribution guidance](https://learn.microsoft.com/en-us/dotnet/core/distribution-packaging)

## Maintenance

The tool adapter owner proposes changes with artifact URLs and reviewed
digests. A release maintainer reviews upstream license and notice changes,
updates the approved manifest via [#139](https://github.com/Suthankan1/codalume/issues/139),
and requires smoke tests for each newly supported target. Verify capabilities,
versions and real diagnostics before expanding the supported version range.
Blocked artifacts stay deferred until the responsible maintainer records a
decision. Concrete managed support is published alongside its verification
evidence.
