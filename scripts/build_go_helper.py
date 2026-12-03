"""Build a release-candidate Go readability helper from the checked-out revision."""

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

from codalume.managed_cache import ManagedTarget, managed_target

_ROOT = Path(__file__).resolve().parents[1]
_SOURCE = Path("tools/codalume-go-readability/main.go")
_VERSION_FILE = Path("src/codalume/__init__.py")
_HELPER = "codalume-go-readability"
_GO_VERSION = "go1.26.0"
_PROTOCOLS = ((1, ()), (2, ("--function-span",)), (3, ("--nesting",)))
_FIXTURE = b"""package demo
func Measure(first, second int) {
 if first > 0 {
  if second > 0 { _ = second }
 }
}
"""


def _git(root: Path, *args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=root, encoding="utf-8", timeout=10).strip()


def _go_environment(cache: Path, target: ManagedTarget) -> dict[str, str]:
    system, _, architecture = target.partition("-")
    return {
        **{key: value for key, value in os.environ.items() if not key.upper().startswith("GO")},
        "GOENV": "off",
        "GO111MODULE": "off",
        "GOTOOLCHAIN": "local",
        "GOPROXY": "off",
        "GOSUMDB": "off",
        "GOWORK": "off",
        "CGO_ENABLED": "0",
        "GOCACHE": str(cache),
        "GOOS": "darwin" if system == "macos" else system,
        "GOARCH": "amd64" if architecture == "x64" else "arm64",
    }


def _sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def _add(archive: zipfile.ZipFile, name: str, content: bytes, *, executable: bool = False) -> None:
    entry = zipfile.ZipInfo(name)
    entry.create_system = 3
    entry.external_attr = (stat.S_IFREG | (0o755 if executable else 0o644)) << 16
    archive.writestr(entry, content, compress_type=zipfile.ZIP_DEFLATED)


def verify_protocol(executable: Path) -> None:
    """Verify the three current helper protocols using only the packaged binary."""
    for version, options in _PROTOCOLS:
        result = subprocess.run(
            [executable, *options],
            input=_FIXTURE,
            capture_output=True,
            check=True,
            cwd=executable.parent,
            timeout=10,
        )
        report = json.loads(result.stdout)
        functions = report["functions"]
        if (
            result.stderr
            or report["schema_version"] != version
            or report["parse_error"] is not None
            or len(functions) != 1
            or functions[0]["name"] != "Measure"
        ):
            raise RuntimeError(f"The packaged helper failed its v{version} handshake.")


def _verify_cli(executable: Path) -> None:
    (executable.parent / "fixture.go").write_bytes(_FIXTURE)
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "from codalume.cli import app; app()",
            "readability",
            "--language=go",
            "--max-function-lines=1",
            "--max-nesting=1",
            "--max-parameters=1",
            "--format=json-v2",
        ],
        cwd=executable.parent,
        env={**os.environ, "PATH": str(executable.parent)},
        capture_output=True,
        timeout=20,
    )
    if result.returncode != 1 or result.stderr:
        raise RuntimeError(
            f"The installed CLI could not run the extracted helper: {result.stderr!r}"
        )
    report = json.loads(result.stdout)
    codes = {finding["code"] for finding in report["diagnostics"]}
    if report["schema_version"] != 2 or codes != {"GO002", "GO003", "GO004"}:
        raise RuntimeError("The installed CLI did not report all three Go readability findings.")


def package_helper(
    target: ManagedTarget,
    output_dir: Path,
    *,
    native_smoke: bool,
    source_root: Path = _ROOT,
    expected_revision: str | None = None,
) -> Path:
    source_root = source_root.resolve(strict=True)
    revision = _git(source_root, "rev-parse", "HEAD")
    if re.fullmatch(r"[0-9a-f]{40}", revision) is None or (
        expected_revision is not None and revision != expected_revision
    ):
        raise RuntimeError("Could not identify the source revision.")
    if Path(_git(source_root, "rev-parse", "--show-toplevel")).resolve() != source_root:
        raise RuntimeError("Select the source checkout root.")
    if _git(
        source_root,
        "status",
        "--porcelain",
        "--untracked-files=no",
        "--",
        str(_SOURCE),
        "LICENSE",
        "pyproject.toml",
        str(_VERSION_FILE),
    ):
        raise RuntimeError("Commit the helper source, package version and license before building.")
    if native_smoke and target != managed_target():
        raise RuntimeError("The smoke test needs a runner matching the target.")
    declared = re.search(
        r'^__version__ = "([0-9]+\.[0-9]+\.[0-9]+(?:a[0-9]+)?)"$',
        (source_root / _VERSION_FILE).read_text(encoding="utf-8"),
        re.MULTILINE,
    )
    if declared is None:
        raise RuntimeError("The source checkout has an unsupported package version.")
    version = declared[1]

    suffix = ".exe" if target.startswith("windows-") else ""
    binary_name = _HELPER + suffix
    with TemporaryDirectory(prefix="codalume-go-helper-") as directory:
        work = Path(directory).resolve()
        env = _go_environment(work / "cache", target)
        go_version = subprocess.check_output(
            ["go", "version"], cwd=source_root, env=env, encoding="ascii", timeout=10
        )
        if not go_version.startswith(f"go version {_GO_VERSION} "):
            raise RuntimeError(f"Building this helper requires {_GO_VERSION}.")
        goroot = subprocess.check_output(
            ["go", "env", "GOROOT"], cwd=source_root, env=env, encoding="utf-8", timeout=10
        ).strip()
        executable = work / binary_name
        subprocess.run(
            [
                "go",
                "build",
                "-trimpath",
                "-buildvcs=false",
                "-ldflags=-buildid=",
                "-o",
                executable,
                _SOURCE,
            ],
            cwd=source_root,
            env=env,
            check=True,
            timeout=150,
        )
        metadata = {
            "schema_version": 1,
            "codalume_version": version,
            "source_revision": revision,
            "target": target.value,
            "go_version": _GO_VERSION,
            "protocol_versions": [version for version, _ in _PROTOCOLS],
            "executable": binary_name,
            "executable_sha256": _sha256(executable),
        }
        output_dir.mkdir(parents=True, exist_ok=True)
        archive_path = output_dir / f"{_HELPER}-{version}-{revision[:12]}-{target}.zip"
        with zipfile.ZipFile(archive_path, "w") as archive:
            _add(archive, binary_name, executable.read_bytes(), executable=True)
            _add(archive, "metadata.json", (json.dumps(metadata, indent=2) + "\n").encode())
            _add(archive, "LICENSE-Codalume.txt", (source_root / "LICENSE").read_bytes())
            _add(archive, "LICENSE-Go.txt", (Path(goroot) / "LICENSE").read_bytes())
        if native_smoke:
            extracted = work / "smoke"
            extracted.mkdir()
            installed = extracted / binary_name
            with zipfile.ZipFile(archive_path) as archive:
                installed.write_bytes(archive.read(binary_name))
            installed.chmod(0o700)
            if _sha256(installed) != metadata["executable_sha256"]:
                raise RuntimeError("The packaged helper failed its executable checksum.")
            verify_protocol(installed)
            _verify_cli(installed)
        checksum = f"{_sha256(archive_path)}  {archive_path.name}\n"
        archive_path.with_suffix(".sha256").write_text(checksum, encoding="ascii")
        print(checksum.strip())
        return archive_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--target", choices=list(ManagedTarget), type=ManagedTarget)
    parser.add_argument("--native-smoke", action="store_true")
    parser.add_argument("--source-root", type=Path, default=_ROOT)
    parser.add_argument("--source-revision")
    args = parser.parse_args()
    package_helper(
        args.target or managed_target(),
        args.out_dir,
        native_smoke=args.native_smoke,
        source_root=args.source_root,
        expected_revision=args.source_revision,
    )


if __name__ == "__main__":
    main()
