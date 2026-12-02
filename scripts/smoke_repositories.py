"""Run opt-in release checks against two pinned public repositories and a mixed fixture."""

import os
import platform
import subprocess
import tempfile
from pathlib import Path

CLICK = "00fadb8904387158ce6e9aa1573be770446895c1"
COBRA = "860791844ed3a2e544a9b9bbbcb14144a948ad20"


def git(root: Path, *args: str) -> str:
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0")
    return subprocess.check_output(["git", *args], cwd=root, env=env, text=True).strip()


def checkout(root: Path, url: str, revision: str) -> None:
    root.mkdir()
    git(root, "init", "--quiet", "--template=")
    git(root, "fetch", "--quiet", "--no-tags", "--depth=1", url, revision)
    git(root, "checkout", "--quiet", "--detach", "FETCH_HEAD")
    if git(root, "rev-parse", "HEAD") != revision:
        raise RuntimeError(f"Unexpected revision for {root.name}")
    print(root.name, revision)


def require_clean(root: Path) -> None:
    if git(root, "status", "--porcelain=v1", "--untracked-files=all", "--ignored"):
        raise RuntimeError(f"Unexpected working-tree changes in {root.name}")
    print(f"{root.name} git status: clean (including ignored paths)")


def check(root: Path, *args: str, expected: int) -> str:
    result = subprocess.run(["codalume", *args], cwd=root, capture_output=True, text=True)
    print(root.name, *args, "=>", result.returncode)
    if result.returncode != expected:
        raise RuntimeError(f"Expected status {expected}. {result.stderr.strip()}")
    return result.stdout


def check_scan(root: Path, expected_files: int) -> None:
    count = len(check(root, "scan", ".", expected=0).splitlines())
    print("Discovered entries:", count)
    if count != expected_files:
        raise RuntimeError(f"Expected {expected_files} entries in {root.name}, found {count}")


def main() -> None:
    print(platform.platform(), "Python", platform.python_version())
    for command in (["codalume", "--version"], ["ruff", "--version"], ["go", "version"]):
        print(subprocess.check_output(command, text=True).strip())
    with tempfile.TemporaryDirectory(prefix="codalume-smoke-") as directory:
        click, cobra, mixed = (Path(directory) / name for name in ("click", "cobra", "mixed"))
        checkout(click, "https://github.com/pallets/click.git", CLICK)
        require_clean(click)
        check_scan(click, 62)
        check(click, "check", "src", "--isolated", expected=1)
        check(click, "format", "src", "--isolated", expected=0)
        require_clean(click)

        checkout(cobra, "https://github.com/spf13/cobra.git", COBRA)
        require_clean(cobra)
        check_scan(cobra, 36)
        check(cobra, "format", ".", "--language=go", expected=0)
        require_clean(cobra)

        mixed.mkdir()
        git(mixed, "init", "--quiet", "--template=")
        (mixed / "app.py").write_bytes(b"import os\n")
        (mixed / "app.go").write_bytes(b"package sample\nvar answer=42\n")
        git(mixed, "add", "--force", ".")
        git(
            mixed,
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=fixture@example.invalid",
            "commit",
            "--quiet",
            "-m",
            "Mixed fixture",
        )
        require_clean(mixed)
        listing = check(mixed, "scan", ".", expected=0).splitlines()
        if listing != ["go\tapp.go", "python\tapp.py"]:
            raise RuntimeError("Unexpected mixed-language discovery")
        check(mixed, "check", ".", "--isolated", expected=1)
        check(mixed, "check", ".", "--language=go", expected=1)
        check(mixed, "format", ".", "--language=go", "--diff", expected=1)
        check(mixed, "scan", "missing", expected=2)
        require_clean(mixed)


if __name__ == "__main__":
    main()
