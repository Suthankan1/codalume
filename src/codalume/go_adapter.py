"""Format Go snapshots with the standard gofmt executable."""

import os
import subprocess

from codalume.discovery import Language, SourceTree, executable
from codalume.source_edit import SourceChange
from codalume.source_io import read_snapshot


class GoFormatError(Exception):
    """The Go formatter was unavailable or could not format source."""


def propose_go_format(sources: SourceTree) -> list[SourceChange]:
    tool = executable("gofmt")
    if tool is None:
        raise GoFormatError("gofmt is required. Install Go and put gofmt on PATH.")
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith("GO")}
    changes = []
    for file in sources.files_for(Language.go):
        before = read_snapshot(sources.root, file)
        try:
            result = subprocess.run(
                [tool],
                cwd=sources.root,
                env=env,
                input=before.content,
                capture_output=True,
                timeout=30,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise GoFormatError(f"gofmt timed out on {file.as_posix()!r}.") from exc
        except (OSError, ValueError) as exc:
            raise GoFormatError(f"Could not run gofmt: {exc}") from exc
        if result.returncode:
            detail = result.stderr.decode("utf-8", errors="replace").partition("\n")[0][:300]
            raise GoFormatError(f"gofmt failed on {file.as_posix()!r}: {detail!r}")
        if before.content != result.stdout:
            changes.append(SourceChange(file, before, result.stdout))
    return changes
