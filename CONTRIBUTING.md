# Contributing to Codalume

Thank you for your interest in contributing to Codalume!

Codalume is an open-source, local-first project for code readability and consistency. It is in **early development**: the CLI and analysis engine are not yet implemented, and project conventions will become more specific as the codebase takes shape.

This guide explains how to propose changes and collaborate while the project is still taking shape.

## Ways to contribute

You can help by:

- Reporting bugs once runnable functionality is available.
- Proposing focused features or improvements.
- Improving documentation and examples.
- Reviewing open issues and pull requests.
- Contributing tests, language adapters, or analysis rules as those areas are implemented.

Questions and design discussions are welcome. Please search existing issues before opening a new one.

## Before making a substantial change

For a new feature, architectural change, or non-trivial refactor:

1. Open an issue describing the problem and the proposed approach.
2. Discuss scope and compatibility with the maintainers.
3. Wait for agreement before investing in a large implementation.

Small documentation corrections and clearly scoped fixes can be submitted directly as pull requests.

## Pull request guidelines

Please keep contributions focused and reviewable.

- Make one logical change per pull request.
- Explain the problem and why the change is useful.
- Link related issues where applicable.
- Update documentation when behaviour, configuration, or supported functionality changes.
- Add or update tests for code changes when a test setup exists.
- Run the relevant checks locally and include their results in the pull request description.
- Avoid unrelated formatting or refactoring changes.
- Do not commit credentials, tokens, private source code, generated build output, or local environment files.

Until project tooling is established, do not assume that a particular formatter, test command, Python version, or release process has been finalized. The maintainers will document these requirements as they are introduced.

## Design principles

Contributions should support the project's intended direction:

- Prefer established language-specific formatters and linters over reimplementing them.
- Respect repository configuration and existing conventions.
- Keep read-only analysis separate from operations that modify files.
- Make proposed changes inspectable and require explicit intent before writing.
- Keep deterministic formatting and safe lint fixes separate from semantic refactoring.
- Keep AI integrations optional; never make an LLM a requirement for core functionality.
- Avoid unnecessary network access, telemetry, and source-code uploads.

## AI-assisted contributions

AI-assisted development is welcome. Contributors remain responsible for every submitted change, including understanding it, checking its licensing and provenance, reviewing generated code, and running appropriate tests. Do not submit large, unreviewed AI-generated changes.

## Commit and review expectations

Use clear commit messages that describe the change. Be prepared to explain important design decisions and respond constructively to review feedback.

Maintainers may request changes, decline contributions that do not fit the project's scope, or close stale or out-of-scope pull requests.

## License

By intentionally submitting a contribution for inclusion in Codalume, you agree that it will be licensed under the repository's [Apache License 2.0](LICENSE), subject to that license's terms. You are responsible for ensuring that you have the right to submit the contribution.

The project does not currently require a separate Contributor License Agreement.

## Questions

For project questions, use GitHub Discussions if enabled, or open an issue when the topic is actionable and not security-sensitive. Never report a suspected security vulnerability in a public issue; follow [SECURITY.md](SECURITY.md) instead.

Thank you for helping make Codalume useful and maintainable!
