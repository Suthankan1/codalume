# Optional Go helper distribution

The helper reads one bounded source snapshot from stdin and relies on the
Go standard library. The source distribution includes
`tools/codalume-go-readability/main.go` and its tests. The Python wheel
remains platform-independent and contains no native helper.

## Install from a matching source archive

Extract the source archive into a directory you trust. From its root, run
the [offline build commands in the README](../README.md#review-go-parameter-counts).
Add the output directory to PATH. On Windows, name the compiled executable
`codalume-go-readability.exe`. A local Go 1.26.0 toolchain was used for
verification. The earliest supported Go toolchain version has not been
established by a compatibility matrix.

The CLI negotiates by operation. The no-argument helper request returns
v1 for parameter counts. `--function-span` requests v2 and adds the physical
end line. `--nesting` requests v3 and adds control-flow depth, retaining the
v2 fields. Existing callers of the earlier requests retain their expected
reports. Select a helper built from the same revision as the CLI when
using the newer metrics.

## Verification

Built from clean revision `35f684840a911d0234308b1734a283c5f6205294`
with Go 1.26.0 on arm64 macOS. The helper built offline from the unpacked
source distribution. The same source cross-compiled to a Windows x86-64
PE executable. Windows execution was outside this experiment.

The wheel and source distribution installed in separate local uv tool
environments from the archives. With the source-built helper, both
reported GO002, GO003, and GO004 from the same fixture and exited 1.
The previous parameter-only CLI used the new helper successfully.
The new CLI also used the previous v1 helper for parameter counts.
Both combinations emitted byte-identical parameter diagnostics.

## Recommendation

Keep the build-from-source workflow for the alpha. It requires a local
Go toolchain only for users who want Go readability, and links the
helper's provenance to the selected Codalume source revision. Prebuilt
assets would remove that user prerequisite but add a release matrix,
per-platform runtime testing, verification of checksums and provenance,
and an additional distribution surface. Reconsider binaries when there
is a maintained release process and a demonstrated installation need.
Keep acquisition and updates explicit.
