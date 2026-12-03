"""Exercise the noninteractive onboarding example using a built wheel."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from codalume.managed_cache import locate_managed_cache
from codalume.managed_install import installed_managed_tool


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel", type=Path)
    args = parser.parse_args()
    wheel = args.wheel.resolve(strict=True)
    with TemporaryDirectory(prefix="codalume-ci-example-") as directory:
        root = Path(directory).resolve()
        isolated = root / "wheel-env"
        subprocess.run(["uv", "venv", "--python", sys.executable, isolated], check=True, timeout=60)
        commands = isolated / ("Scripts" if os.name == "nt" else "bin")
        suffix = ".exe" if os.name == "nt" else ""
        subprocess.run(
            ["uv", "pip", "install", "--python", commands / f"python{suffix}", wheel],
            check=True,
            timeout=120,
        )
        launcher = commands / f"codalume{suffix}"
        home, empty, workspace = (
            root / name for name in ("private-home", "empty-path", "workspace")
        )
        for path in (home, empty, workspace):
            path.mkdir(mode=0o700)
        env = {
            **{
                key: value
                for key, value in os.environ.items()
                if key.upper() in {"SYSTEMROOT", "WINDIR"}
            },
            "HOME": str(home),
            "XDG_CACHE_HOME": str(home),
            "USERPROFILE": str(home),
            "LOCALAPPDATA": str(home),
            "PATH": str(empty),
            "NO_COLOR": "1",
        }
        cache = locate_managed_cache(home=home, environ=env)

        def invoke(*args: str, expected: int = 0, tool_path: Path = empty) -> str:
            result = subprocess.run(
                [launcher, *args],
                cwd=workspace,
                env={**env, "PATH": str(tool_path)},
                stdin=subprocess.DEVNULL,
                capture_output=True,
                encoding="utf-8",
                timeout=150,
            )
            if result.returncode != expected:
                raise RuntimeError(
                    f"Unexpected exit status for {args!r}: {result.returncode}. {result.stderr}"
                )
            return result.stdout

        source = workspace / "example.py"
        source.write_bytes(b"print(missing)\n")
        policy = workspace / ".codalume.toml"
        policy.write_text(invoke("policy"), encoding="utf-8")
        offline_miss = json.loads(invoke("setup", "--offline", "--format=json-v1", expected=2))
        if offline_miss["result"]["coverage"][0]["reason"] != "offline" or cache.directory.exists():
            raise RuntimeError("Offline setup downloaded tools or emitted an unexpected reason.")
        invoke("setup", "--tool", "ruff", "--yes")
        invoke("setup", "--offline", "--format=json-v1")
        ruff = installed_managed_tool(cache, "ruff")
        if ruff is None:
            raise RuntimeError("The verified Ruff pin was missing after approved setup.")
        annotation = invoke(
            "audit", "--policy", "--format=github", tool_path=ruff.parent, expected=1
        )
        if not annotation.startswith("::error file=example.py,line=1,col=7,title=F821::"):
            raise RuntimeError("The annotation did not identify the verified code location.")
        if source.read_bytes() != b"print(missing)\n":
            raise RuntimeError("The read-only audit changed its input.")
        print(annotation, end="")
        source.write_bytes(b"print(42)\n")
        if invoke("audit", "--policy", "--format=github", tool_path=ruff.parent):
            raise RuntimeError("A clean audit emitted an annotation.")
        terraform = workspace / "unavailable.tf"
        terraform.write_bytes(b'x="value"\n')
        partial = json.loads(invoke("analyze", "--format=json-v1", expected=2))["result"]
        coverage = {row["id"]: row["state"] for row in partial["coverage"]}
        if partial["outcome"] != "partial" or coverage.get("terraform:check") != "missing":
            raise RuntimeError("Incomplete coverage was not explicit in the machine report.")
        if source.read_bytes() != b"print(42)\n" or terraform.read_bytes() != b'x="value"\n':
            raise RuntimeError("Read-only analysis changed the fixture.")
        policy.unlink()
        if invoke("audit", "--policy", "--format=github", tool_path=ruff.parent, expected=2):
            raise RuntimeError("Failed audit emitted partial annotations.")
        print("No prompts. Offline, clean, findings, partial and operational outcomes verified.")


if __name__ == "__main__":
    main()
