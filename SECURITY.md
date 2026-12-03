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

## Managed-tool and editor security boundaries

Codalume verifies managed tools against its approved manifest and requires
explicit permission before downloading them. Workspace configuration
selects supported checks. The editor checks Workspace Trust before starting
its packaged native core. Analysis stays local, and source writes require
an explicit operation. Native tools run with the invoking user's permissions.

See the [managed-tool and editor trust boundary review](docs/trust-boundary-review.md)
for the implemented controls, verification and release gates.

## Scope

This policy covers security vulnerabilities in Codalume's own source code and officially maintained project infrastructure. Vulnerabilities in third-party dependencies should be reported to their respective maintainers as well; please let us know if they create a directly exploitable risk in Codalume.
