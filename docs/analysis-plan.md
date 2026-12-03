# Planning analysis in development builds

```sh
codalume analyze --plan .
codalume analyze --plan . --language python --language typescript
codalume analyze --plan . --policy --format json-v1
```

The default plan selects one check for each supported language with files
in the selected workspace, using the same default modes as the explicit
[audit policy](repository-policy.md). Python lint and JavaScript-family
formatting start in isolated mode. Go, Java, Terraform and C# select the
existing formatting checks. A scoped policy selected with `--policy` takes
precedence and can request an additional isolated JavaScript-family lint
check. Explicit language selections apply to the default plan.

A plan checks for usable trusted tool paths without downloading. It reports
missing tools and explicitly requested unsupported languages. It succeeds
with an empty report when the workspace has no selected source files.
The plan uses the [versioned status envelope](setup-analysis-protocol.md).
The `extensions.plan` array lists the operation IDs, modes and tools.
