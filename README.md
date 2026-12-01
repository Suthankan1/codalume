# Codalume

**Illuminate your code.**

Codalume is an open-source, local-first tool for improving code readability and consistency across repositories. It aims to help developers understand and maintain code written by people or AI coding assistants, while respecting each project's existing conventions.

> **Project status: Early development.** The CLI and analysis engine are not yet implemented. Features described below are planned, not currently available. Codalume is not ready for production use.

## Why Codalume?

Code can run correctly and still be difficult to read, inconsistent with the rest of a repository, or expensive to maintain. This can happen with manually written code as well as code produced by AI coding assistants.

Existing formatters and linters solve important parts of this problem. Codalume's goal is to provide a unified, repository-aware experience around those tools and add explainable readability analysis—without trying to replace every language-specific tool.

## Project goals

- **Consistent code:** Integrate established formatters and linters instead of reimplementing them.
- **Repository-aware analysis:** Respect existing project configuration and conventions.
- **Useful readability feedback:** Identify structural patterns that may make code harder to understand, and explain why they matter.
- **Safe, reviewable changes:** Preview diffs and make write operations explicit.
- **Language-independent experience:** Provide one consistent workflow across supported languages.
- **Local-first privacy:** Analyze code locally by default, with no source upload or telemetry by default.
- **AI-optional:** Support AI-assisted suggestions in the future without requiring an LLM for core functionality.

## Planned capabilities

The initial product is planned as a command-line tool with these capabilities:

1. Discover a repository, its source files, and relevant configuration.
2. Detect supported programming languages.
3. Run configured language-specific formatters and linters through adapters.
4. Normalize findings into a consistent diagnostic format.
5. Report readability concerns with locations, severity, and explanations.
6. Preview proposed changes before applying them.
7. Produce both human-readable terminal output and machine-readable JSON.

Semantic refactoring is deliberately separate from formatting and safe lint fixes. Any future AI-generated refactoring suggestions will be optional, opt-in, and subject to developer review. Codalume will not silently apply semantic changes.

## Planned language rollout

The initial implementation will focus on a small, well-tested set of integrations:

| Stage | Language | Planned tools |
| --- | --- | --- |
| Initial | Python | Ruff |
| Next | Java | Google Java Format and selected static-analysis tools |
| Next | Go | gofmt and selected lint tools |
| Later | JavaScript / TypeScript | Prettier or Biome, plus ESLint where appropriate |
| Later | C# | dotnet format and .NET analyzers |
| Later | Terraform | terraform fmt and TFLint |

The exact integrations and supported versions will be documented as they are implemented. Codalume will respect project-specific tool configuration wherever possible.

## Design principles

- Prefer deterministic language tools for formatting and linting.
- Keep the core small and extensible through adapters.
- Treat readability findings as explainable signals, not absolute judgments.
- Never modify files during a read-only scan.
- Require explicit user intent before writing changes.
- Handle paths and external processes defensively.
- Keep AI integrations optional and disabled by default.
- Avoid unnecessary services, databases, or cloud dependencies in the initial release.

## Development direction

The current engineering direction is a Python modular monolith with a CLI-first interface. Planned components include:

- CLI and command handling
- Repository and configuration discovery
- Language and tool adapters
- Analysis orchestration
- Normalized diagnostics
- Readability analysis
- Diff and safe-fix handling
- Terminal and JSON reporting

This architecture is a starting direction, not a promise that every planned component already exists. The design will evolve through small, tested increments.

## Roadmap

- [ ] Establish repository, packaging, documentation, and continuous integration foundations.
- [ ] Implement the initial CLI and version/help commands.
- [ ] Add repository and source-file discovery.
- [ ] Integrate Python formatting and lint checks through Ruff.
- [ ] Add normalized diagnostics and JSON reporting.
- [ ] Add a safe diff and explicit write workflow.
- [ ] Introduce explainable Python readability checks.
- [ ] Expand language support.
- [ ] Add GitHub Actions and IDE integrations.
- [ ] Explore optional, review-first AI suggestions.

Roadmap items may change as the project is implemented and evaluated.

## Getting started

Codalume is under active initial development. There is no installable release or working CLI yet.

For now, you can follow the repository to watch progress, open an issue to discuss an idea, or contribute to project planning. Installation and usage instructions will be added when the first runnable version is available.

## Contributing

Contributions, questions, bug reports, and thoughtful feature proposals will be welcome. The contribution guide and community guidelines are being prepared as part of the repository foundation.

Before opening a pull request, please check existing issues and describe the problem your change is intended to solve. Please do not submit generated or broad refactoring changes without a clear, reviewable scope.

## Privacy

The intended default is local processing. The initial product is not planned to upload source code, collect telemetry, or require an AI provider. Any future networked or AI-assisted capability will be explicit and opt-in.

## License

Codalume is licensed under the [Apache License 2.0](LICENSE).

---

**Codalume — Illuminate your code.**
