"""Run local tools with a deadline and bounded output capture."""

import os
import signal
import subprocess
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path
from typing import BinaryIO

_STDOUT_LIMIT = 32 * 1024 * 1024
_STDERR_LIMIT = 1024 * 1024
_POLL_SECONDS = 0.01


class ToolOutputError(Exception):
    """A tool produced more output than Codalume can capture."""


def _checked_size(stream: BinaryIO, limit: int, name: str) -> int:
    size = os.fstat(stream.fileno()).st_size
    if size > limit:
        raise ToolOutputError(f"Tool {name} exceeded {limit} bytes.")
    return size


def _capture(stream: BinaryIO, limit: int, name: str) -> bytes:
    size = _checked_size(stream, limit, name)
    stream.seek(0)
    content = stream.read(size + 1)
    if len(content) != size:
        raise ToolOutputError(f"Tool {name} changed after the tool exited.")
    return content


def run_tool(
    command: list[str],
    *,
    cwd: Path,
    env: dict[str, str],
    content: bytes | None = None,
    timeout: float = 30,
) -> subprocess.CompletedProcess[bytes]:
    # Private temporary files keep output out of memory until its size is checked.
    # A descendant retaining an output handle cannot keep a pipe reader blocked.
    with ExitStack() as stack:
        stdout = stack.enter_context(tempfile.TemporaryFile())
        stderr = stack.enter_context(tempfile.TemporaryFile())
        stdin: int | BinaryIO = subprocess.DEVNULL
        if content is not None:
            stdin = stack.enter_context(tempfile.TemporaryFile())
            stdin.write(content)
            stdin.seek(0)

        with subprocess.Popen(
            command,
            cwd=cwd,
            env=env,
            stdin=stdin,
            stdout=stdout,
            stderr=stderr,
            start_new_session=os.name == "posix",
        ) as process:
            deadline = time.monotonic() + timeout
            try:
                while process.poll() is None:
                    _checked_size(stdout, _STDOUT_LIMIT, "stdout")
                    _checked_size(stderr, _STDERR_LIMIT, "stderr")
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise subprocess.TimeoutExpired(command, timeout)
                    try:
                        process.wait(timeout=min(_POLL_SECONDS, remaining))
                    except subprocess.TimeoutExpired:
                        continue
            finally:
                if process.returncode is None:
                    if os.name == "posix":
                        # The unreaped leader reserves this group ID until Popen exits.
                        try:
                            os.killpg(process.pid, signal.SIGKILL)
                        except ProcessLookupError:
                            pass
                        except PermissionError:
                            process.kill()
                    else:
                        process.kill()

        return subprocess.CompletedProcess(
            command,
            process.returncode,
            _capture(stdout, _STDOUT_LIMIT, "stdout"),
            _capture(stderr, _STDERR_LIMIT, "stderr"),
        )
