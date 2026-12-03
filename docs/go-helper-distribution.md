# Optional Go helper distribution

The helper reads one bounded source snapshot from stdin and relies on the
Go standard library. The source distribution includes
`tools/codalume-go-readability/main.go` and its tests. The Python wheel
remains platform-independent and contains no native helper.

## Use a verified prebuilt helper

The [helper-only prerelease](https://github.com/Suthankan1/codalume/releases/tag/go-helper-v0.1.0-alpha.3)
contains Linux x64 and arm64, macOS arm64, and Windows x64 helpers built
from the exact Codalume Alpha 3 release source. Verify the SHA-256 sidecar
and put the extracted executable in a trusted directory on PATH to use it
with the original Alpha 3 CLI.

Development builds can verify the pinned archive and cache its native
executable directly. Approve setup once, then run readability offline.

```sh
codalume setup . --tool codalume-go-readability --yes
codalume readability . --language go --managed --max-function-lines 40 --max-nesting 3
```

Managed readability verifies the cached helper independently of `gofmt`.
Neither a Go SDK nor a compiler is needed to use the prebuilt helper.
macOS x64 and Windows arm64 retain the source-build option below.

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

## Prebuilt candidate verification

```sh
uv run --locked python scripts/build_go_helper.py --out-dir dist/go-helper-candidate --native-smoke
```

The candidate script reads the exact Git revision and builds the existing
helper with Go 1.26.0, without module downloads or the user's Go environment
configuration. The archive includes the native executable, its SHA-256,
Codalume version, source revision, target, supported protocol versions,
and license texts. The separate checksum covers the archive. The native
smoke opens the produced archive and runs protocol versions 1, 2 and 3
from the extracted binary.

The [candidate CI workflow](../.github/workflows/go-helper-candidate.yml)
checks Linux x64 and arm64, macOS arm64 and Windows x64. A manual run accepts
the full approved source commit, checks out that revision separately from the
build tooling, and retains each verified archive and checksum as a CI artifact.
The native smoke runs both the three protocol handshakes and the CLI against
the extracted executable with no Go compiler on its PATH. Release publication
requires separate approval and a comparison of the recorded source, target,
protocols, and checksums before using the candidate archives.
