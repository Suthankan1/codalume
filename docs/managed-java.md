# Managed Java formatting in development builds

Check the pinned native formatter's readiness or download size, then
explicitly approve setup from the workspace.

```sh
codalume setup --tool google-java-format
codalume setup --tool google-java-format --yes
codalume format --managed --language java --diff
codalume check --managed --language java --format json-v2
```

Codalume pins Google Java Format 2.0.0 native assets for Linux x64 and arm64,
macOS arm64, and Windows x64. The official native images run without a
separately installed JDK. Setup verifies the upstream bytes, activates the
binary in the private cache, and checks the exact version. Cache-only
commands report an actionable error if the executable cannot start or
reports a different version.
[Pinned release](https://github.com/google/google-java-format/releases/tag/v2.0.0)
[Upstream native image build](https://github.com/google/google-java-format/blob/v2.0.0/.github/workflows/release.yml)

Managed setup is deferred for macOS x64 and Windows arm64. Those targets
can use the existing local Java formatter integration. The JAR requires
a compatible JDK and remains outside managed setup. Managed installation
uses direct upstream downloads and preserves global `JAVA_HOME`, PATH and
SDKs. Review the formatter and native runtime component notices before any
future redistribution.
[Formatter license](https://github.com/google/google-java-format/blob/v2.0.0/LICENSE)
[GraalVM Community Edition licensing](https://www.graalvm.org/faq/)
