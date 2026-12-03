# Fresh standalone onboarding verification

Use the optional `onboarding` input on the
[standalone candidate workflow](../.github/workflows/standalone-candidate.yml)
to run live tool setup on Linux x64 and arm64, macOS arm64, and Windows x64.
The workflow builds and verifies the exact source revision before testing the
extracted bundle. It retains one onboarding report per native runner.

The smoke starts with an empty PATH and a fresh private tool cache. The
fixture contains Python, Go, Java, JavaScript, TypeScript, Terraform, and C#.
Passive status and initial analysis report missing or unsupported checks.
Python built-in readability runs before any tool is prepared.

The smoke approves one project setup for Ruff, gofmt, Biome, and Google
Java Format, then separately approves the optional Go readability helper.
It repeats setup offline and confirms that all downloaded tools are usable
without adding to PATH or changing global SDKs. Terraform and CSharpier
remain explicitly unavailable in this fixture because they use compatible
local installations. Their absence keeps the mixed analysis result partial.

The report records pinned download sizes, observed setup time, and coverage.
It confirms that a corrupt cache entry fails verification, a failed update
preserves the activation marker and unrelated staging, and approved recovery
activates a verified replacement. All source bytes and paths are checked
after the run. Separate cache tests exercise failure while an earlier pinned
version remains usable.

To repeat the smoke locally, use a verified ZIP and its SHA-256 sidecar.

```sh
uv run --locked python -m scripts.smoke_standalone_onboarding \
  /path/to/codalume-candidate.zip --source-revision APPROVED_COMMIT \
  --evidence /path/to/onboarding.json
```

Standalone launchers use the host's TLS trust. When frozen OpenSSL cannot
locate its CA file, macOS and Linux use a standard system bundle when one is
present. Set `SSL_CERT_FILE` or `SSL_CERT_DIR` to select an explicit trust
store. HTTPS and the pinned artifact digests remain required.
