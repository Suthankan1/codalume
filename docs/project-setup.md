# Project-scoped setup in development builds

Run status to see the verified cached tools for the source files Codalume
discovers. The setup plan includes only nonempty selected check scopes.
JavaScript and TypeScript appear as separate scopes and share one Biome
download. Deferred tools appear as unsupported with the applicable reason.

```sh
codalume status .
codalume setup .
codalume setup --language python --yes
codalume setup --offline --format json-v1
```

Status inspects the cache and performs no tool download or version probe.
Interactive setup displays the plan and byte counts before requesting
approval. Noninteractive and JSON modes require `--yes` to authorize
downloads and never prompt. Offline mode only inspects existing cache state.
Use `setup --tool` to select a single supported managed tool explicitly.

The separate [machine protocol](setup-analysis-protocol.md) returns a
versioned terminal result with readiness for each scope. Pending download
sizes are available in `extensions.downloads`. Human plans and prompts
use text mode. A ready plan returns 0. Blocked, failed and cancelled plans
return 2. A partial plan preserves each completed scope's readiness.
