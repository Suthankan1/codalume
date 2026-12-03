# Review Python improvements

Prepare the pinned Ruff tool, then generate a patch for the whole workspace or
for a selected Python file.

```sh
codalume setup . --tool ruff --yes
codalume improve .
codalume improve . --file src/example.py --operation format
```

`improve` starts with isolated, safe Ruff lint fixes, followed by formatting.
Use `--operation fix` or `--operation format` for a single step. The preview
writes a unified diff to stdout and a review token to stderr. It makes no
source changes and exits with status 1 when there is a patch to review.

To approve the exact preview, repeat the command with the same scope and
operation and add `--apply TOKEN`, replacing `TOKEN` with the displayed value.
Codalume recomputes the preview and checks the token against the current file
identities, source bytes, and proposed result. A changed preview requires a
fresh review. On supported platforms, guarded writes replace each approved file
individually. A failure or cancellation can leave previously completed files in
place. Run a fresh preview before retrying.

After a successful write, Codalume reports remaining Python lint findings in
the selected scope. A successful apply has status 0 with no findings and status
1 with findings. An unavailable write, stale token, error, or cancellation has
status 2. The existing `format` and `fix` commands keep their own behavior.

Editor integrations can select one file with `--file` and `--format json-v1`.
A preview returns schema version 1, the echoed operation and path, guarded
write availability, a review token, and base64 snapshots of the exact
original and proposed bytes. A clean result has status 0 and no snapshots.
A confirmed apply returns status 0 with the operation and path. Its caller
can run analysis to refresh diagnostics. An operational failure returns
status 2 with empty stdout.
