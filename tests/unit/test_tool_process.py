import os
import subprocess
import sys
from pathlib import Path

import pytest

from codalume import tool_process
from codalume.tool_process import ToolOutputError, run_tool


def test_run_tool_captures_input_output_and_status(tmp_path: Path) -> None:
    command = [
        sys.executable,
        "-c",
        "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read()); "
        "sys.stderr.buffer.write(b'details'); sys.exit(3)",
    ]

    result = run_tool(command, cwd=tmp_path, env=dict(os.environ), content=b"raw\x00bytes")

    assert (result.returncode, result.stdout, result.stderr) == (3, b"raw\x00bytes", b"details")


@pytest.mark.parametrize("name", ["stdout", "stderr"])
def test_run_tool_rejects_output_past_the_limit(tmp_path: Path, monkeypatch, name: str) -> None:
    monkeypatch.setattr(tool_process, f"_{name.upper()}_LIMIT", 64)
    command = [sys.executable, "-c", f"import sys; sys.{name}.buffer.write(b'a' * 80)"]

    with pytest.raises(ToolOutputError, match=rf"{name} exceeded 64 bytes"):
        run_tool(command, cwd=tmp_path, env=dict(os.environ))


def test_run_tool_enforces_its_deadline(tmp_path: Path) -> None:
    command = [sys.executable, "-c", "from time import sleep; sleep(10)"]

    with pytest.raises(subprocess.TimeoutExpired):
        run_tool(command, cwd=tmp_path, env=dict(os.environ), timeout=0.1)
