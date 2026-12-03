"""Build and identify reviewable snapshots for explicit Python source improvements."""

import hashlib
import os
from enum import StrEnum

from codalume.discovery import SourceTree
from codalume.managed_setup import require_analysis_tool
from codalume.ruff_adapter import propose_changes
from codalume.source_edit import SourceChange, apply_changes
from codalume.source_io import SourceError, fingerprint


class ImprovementOperation(StrEnum):
    both = "both"
    fix = "fix"
    format = "format"


def propose_improvements(
    sources: SourceTree, operation: ImprovementOperation
) -> list[SourceChange]:
    """Use the verified Ruff cache and isolated rules for every selected Python file."""
    if not sources.python_files:
        return []
    executable = require_analysis_tool("ruff", sources.repository or sources.root)
    return propose_changes(
        sources,
        lint_fixes=operation != ImprovementOperation.format,
        isolated=True,
        executable_path=executable,
        format_after_fixes=operation == ImprovementOperation.both,
    )


def review_token(
    sources: SourceTree, operation: ImprovementOperation, changes: list[SourceChange]
) -> str:
    """Bind approval to the selected scope, file identities, and exact proposed bytes."""
    digest = hashlib.sha256(b"codalume-improve-v1\0")

    def add(value: bytes) -> None:
        digest.update(len(value).to_bytes(8, "big"))
        digest.update(value)

    add(os.fsencode(sources.root))
    add(operation.value.encode("ascii"))
    add(str(len(sources.python_files)).encode("ascii"))
    for file in sources.python_files:
        add(os.fsencode(file))
    for change in changes:
        add(os.fsencode(change.file))
        add(str(fingerprint(change.before.info)).encode("ascii"))
        add(change.before.content)
        add(change.after)
    return digest.hexdigest()


def apply_improvements(
    sources: SourceTree,
    operation: ImprovementOperation,
    changes: list[SourceChange],
    approval: str,
) -> None:
    """Reject changed previews before passing the approved bytes to guarded writes."""
    if not changes or approval != review_token(sources, operation, changes):
        raise SourceError(
            "The improvement preview changed. Review a fresh preview before applying."
        )
    apply_changes(sources.root, changes, describe_cancellation=True)
