"""Exercise the approved Java Native Image from a clean cache and without Java on PATH."""

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from typer.testing import CliRunner

from codalume.cli import app
from codalume.managed_cache import locate_managed_cache, managed_target
from codalume.managed_install import installed_managed_tool

_TOOL = "google-java-format"


def main() -> None:
    target = managed_target()
    if len(sys.argv) > 1 and target != sys.argv[1]:
        raise RuntimeError(f"Expected target {sys.argv[1]}, got {target}.")
    with TemporaryDirectory(prefix="codalume-java-smoke-") as directory:
        root = Path(directory).resolve()
        workspace = root / "workspace"
        workspace.mkdir()
        source = workspace / "Sample.java"
        original = b"class Sample{int answer(){return 42;}}\n"
        source.write_bytes(original)
        cache = locate_managed_cache(
            target=target,
            home=root,
            environ={"LOCALAPPDATA": str(root), "XDG_CACHE_HOME": str(root)},
        )
        empty_path = root / "empty-path"
        empty_path.mkdir()
        env = {"PATH": str(empty_path), "JAVA_HOME": str(root / "no-jdk")}
        runner = CliRunner()
        setup = ["setup", str(workspace), "--tool", _TOOL]
        with patch("codalume.managed_setup.locate_managed_cache", return_value=cache):
            acquired = runner.invoke(app, [*setup, "--yes"], env=env)
            if acquired.exit_code or acquired.stdout != f"{_TOOL} 2.0.0 ready.\n":
                raise RuntimeError(f"Java setup failed: {acquired.output}")
            executable = installed_managed_tool(cache, _TOOL)
            if executable is None:
                raise RuntimeError("No active Java formatter after setup.")
            with patch(
                "codalume.managed_artifacts.http.client.HTTPSConnection",
                side_effect=AssertionError("Offline operation reached transport."),
            ):
                offline = runner.invoke(app, [*setup, "--offline"], env=env)
                if offline.exit_code or offline.stdout != acquired.stdout:
                    raise RuntimeError(f"Offline Java setup failed: {offline.output}")
                for command, options in (
                    ("check", ["--format=json-v2"]),
                    ("format", ["--diff"]),
                ):
                    args = [command, str(workspace), "--language=java", *options]
                    managed = runner.invoke(app, [*args, "--managed"], env=env)
                    legacy = runner.invoke(app, args, env={**env, "PATH": str(executable.parent)})
                    if managed.exit_code != 1 or legacy.exit_code != 1:
                        raise RuntimeError(
                            f"Java {command} failed: {managed.output} {legacy.output}"
                        )
                    if managed.stdout != legacy.stdout:
                        raise RuntimeError(
                            f"Java {command} output differed between resolution modes."
                        )
                    if command == "check":
                        report = json.loads(managed.stdout)
                        if [item["code"] for item in report["diagnostics"]] != ["JAVA001"]:
                            raise RuntimeError("Java format finding did not match.")
        if source.read_bytes() != original:
            raise RuntimeError("Java previews changed the fixture.")
        print(f"{target}: native setup, offline reuse and Java diagnostic and diff parity passed.")


if __name__ == "__main__":
    main()
