# Standalone candidate artifacts

The [standalone candidate workflow](../.github/workflows/standalone-candidate.yml)
builds one-folder executables on Linux x64 and arm64, macOS arm64, and
Windows x64. It retains ZIP archives and SHA-256 sidecars as CI artifacts.
The archive name includes the Codalume version, source commit prefix, and
target. `candidate-manifest.json` records the full source commit, build
Python and packager versions, locked runtime distribution versions and their
license metadata, and per-file SHA-256 digests. The bundle includes the
Codalume and CPython licenses and the installed dependency metadata.

From a clean checkout, use CPython 3.11, uv, and Go 1.26.0 to reproduce
the build and smoke. Go builds only the temporary cancellation probe.

```sh
uv run --locked --python 3.11 python -m scripts.build_standalone_candidate \
  --source-revision "$(git rev-parse HEAD)" --out-dir dist/standalone-candidate
```

The verification checks the archive and extracted file digests, then runs
the extracted CLI with an empty PATH. The fixture compares help, version,
UTF-16 JSON, and statuses 0, 1, and 2 with the locked Python wheel. A native
helper fixture verifies that cancellation leaves neither the CLI nor its
child running. POSIX sends an interrupt to the CLI. Windows terminates the
test process tree. The build records exact inputs and platform, and makes
no claim of bit-for-bit equality across machines.

## Promotion check

Candidate output is for native verification. Any public distribution needs
separate approval and the release signing review. On macOS, sign the native
bundle with an authorized Developer ID Application identity and submit the
distribution to Apple's notarization service. On Windows, Authenticode-sign
and timestamp the native launcher using the approved publisher identity.
[Apple notarization requirements](https://developer.apple.com/documentation/security/resolving-common-notarization-issues) · [Microsoft signature verification](https://learn.microsoft.com/en-us/windows/win32/seccrypto/using-signtool-to-verify-a-file-signature)

After signing, regenerate the file inventory and outer checksum from the
signed bytes. Verify on the native target before promotion.

```sh
uv run --locked python -m scripts.build_standalone_candidate \
  --source-revision APPROVED_COMMIT --verify-release /path/to/signed-candidate.zip
```

This command fails on checksum, source, platform, runtime, or required OS
signing errors. On macOS it checks Codesign and Gatekeeper. Windows requires
a valid Authenticode result. Linux verifies the pinned source, archive,
and executable startup in this pipeline. The command performs no upload.
The workflow deliberately retains candidate files for review before any
publication decision.
