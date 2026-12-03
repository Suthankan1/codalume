# Security Policy

## Project status

Codalume is in early development. It does not yet have a published stable release or a guaranteed security-response service level. This policy describes how to report a suspected vulnerability responsibly.

## Reporting a vulnerability

**Please do not report security vulnerabilities through public GitHub issues, discussions, or pull requests.**

Use GitHub's private vulnerability reporting feature for this repository if the **Report a vulnerability** option is available under the repository's **Security** tab.

If private vulnerability reporting is not available, contact the project maintainer privately using a contact method listed on the [maintainer's GitHub profile](https://github.com/Suthankan1). Do not include exploit details in a public issue while requesting contact.

When reporting, include as much of the following information as you can safely provide:

- A short description of the suspected vulnerability.
- The affected commit, version, file, or component, if known.
- Steps to reproduce the issue.
- The potential impact and any relevant configuration.
- A minimal proof of concept, if one is necessary and safe to share.

Please avoid sending credentials, access tokens, private repository contents, or other unrelated sensitive information.

## Coordinated disclosure

Please allow the maintainer a reasonable opportunity to investigate and prepare a fix before publicly disclosing the vulnerability. We will work with the reporter on an appropriate disclosure timeline where possible.

Do not access, modify, or delete data that does not belong to you; disrupt services; or perform testing against systems without authorization.

## Supported versions

Codalume currently ships pre-releases. Security fixes, when applicable,
land on the actively maintained `main` branch. Use the latest alpha or
review `main` for fixes. Separate maintenance branches for earlier alphas
are outside the current support scope.

## Planned managed-tool and editor security boundaries

The zero-configuration roadmap is proposed work, not an implemented security
feature. Contributions that download or execute tools must document their
threat model, artifact provenance, integrity verification, supported platforms,
cache ownership and extraction limits. Repository configuration must not be
allowed to select arbitrary download URLs or executable commands. Downloads
must be explicitly approved, and ordinary existing read-only CLI operations
must not silently acquire new network or write side effects. Never run tools
in untrusted editor workspaces by default. Source-code upload and telemetry
remain off by default; no privileged or global package-manager changes without
an explicit product decision. Native subprocesses are not a security sandbox.

See [the DX architecture proposal](docs/zero-configuration-dx.md). Report actual
vulnerabilities privately using the process above, not as public roadmap issues.

## Scope

This policy covers security vulnerabilities in Codalume's own source code and officially maintained project infrastructure. Vulnerabilities in third-party dependencies should be reported to their respective maintainers as well; please let us know if they create a directly exploitable risk in Codalume.
