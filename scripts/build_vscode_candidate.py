"""Package a verified native core into an inspected, platform-specific VSIX."""

import argparse
import hashlib
import json
import re
import shutil
import stat
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from scripts.build_standalone_candidate import _ROOT, _build_revision, _safe_name, digest
from scripts.stage_vscode_core import stage

from codalume.managed_cache import managed_target

_TARGETS = {
    "linux-x64": "linux-x64",
    "linux-arm64": "linux-arm64",
    "macos-arm64": "darwin-arm64",
    "windows-x64": "win32-x64",
}
_OPC = {"[Content_Types].xml", "extension.vsixmanifest"}
_VSCE_NAMES = {"README.md": "readme.md", "LICENSE": "LICENSE.txt"}


def verify_vsix(archive: Path, staging: Path, target: str, version: str) -> None:
    """Check the VSIX catalog and the exact compiled code and native bytes."""
    files = {}
    for path in staging.rglob("*"):
        if path.is_file():
            name = path.relative_to(staging).as_posix()
            files[f"extension/{_VSCE_NAMES.get(name, name)}"] = path
    with ZipFile(archive) as bundle:
        entries = bundle.infolist()
        names = {item.orig_filename for item in entries}
        if (
            len({item.orig_filename.casefold() for item in entries}) != len(entries)
            or names != files.keys() | _OPC
            or any(
                not _safe_name(item.orig_filename)
                or stat.S_ISLNK(item.external_attr >> 16)
                or item.flag_bits & 1
                or item.file_size > 64 * 1024 * 1024
                for item in entries
            )
        ):
            raise RuntimeError("The VSIX contains an unexpected or unsupported file inventory.")
        manifest = ET.fromstring(bundle.read("extension.vsixmanifest"))
        identity = manifest.find(".//{*}Identity")
        prerelease = manifest.find(".//{*}Property[@Id='Microsoft.VisualStudio.Code.PreRelease']")
        if (
            identity is None
            or identity.get("Id") != "codalume"
            or identity.get("Publisher") != "codalume"
            or identity.get("Version") != version
            or identity.get("TargetPlatform") != target
            or prerelease is None
            or prerelease.get("Value") != "true"
        ):
            raise RuntimeError("The VSIX identity does not match its requested version and target.")
        for name, path in files.items():
            if name == "extension/readme.md":
                continue  # VSCE rewrites relative README links for the package.
            entry = bundle.getinfo(name)
            if name.endswith("/codalume") and not (entry.external_attr >> 16) & stat.S_IXUSR:
                raise RuntimeError("The packaged Codalume launcher lacks executable permissions.")
            if entry.file_size != path.stat().st_size:
                raise RuntimeError(f"The VSIX file does not match staging: {name}")
            with bundle.open(name) as stream:
                actual = hashlib.file_digest(stream, "sha256").hexdigest()
            if actual != digest(path):
                raise RuntimeError(f"The VSIX file does not match staging: {name}")


def build(archive: Path, output: Path, revision: str, *, baseline: bool = False) -> Path:
    """Build a local preview candidate, or a lower version for upgrade testing."""
    _build_revision(revision)
    target = _TARGETS[managed_target().value]
    editor = _ROOT / "editors/vscode"
    node_modules = editor / "node_modules"
    manifest = json.loads((editor / "package.json").read_text(encoding="utf-8"))
    for field in ("devDependencies", "scripts", "overrides"):
        manifest.pop(field, None)
    version = "0.0.9" if baseline else manifest["version"]
    if not isinstance(version, str) or not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise RuntimeError("The VSIX candidate requires an explicit numeric extension version.")
    manifest["version"] = version
    manifest["files"] = ["out", "cores", "README.md", "LICENSE"]
    output.mkdir(parents=True, exist_ok=True)
    destination = output.resolve(strict=True) / f"codalume-{version}-{revision[:12]}-{target}.vsix"
    sidecar = destination.with_suffix(".sha256")
    if destination.exists() or sidecar.exists() or destination.is_symlink() or sidecar.is_symlink():
        raise RuntimeError("The VSIX candidate output already exists.")
    with TemporaryDirectory(prefix="codalume-vsix-") as temp:
        temporary = Path(temp)
        staging = temporary / "extension"
        staging.mkdir()
        (staging / "package.json").write_text(
            json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
        )
        shutil.copyfile(_ROOT / "LICENSE", staging / "LICENSE")
        shutil.copyfile(editor / "README.md", staging / "README.md")
        subprocess.run(
            [
                "node",
                node_modules / "typescript/bin/tsc",
                "-p",
                editor / "tsconfig.json",
                "--outDir",
                staging / "out",
            ],
            cwd=editor,
            check=True,
            timeout=60,
        )
        stage(archive, staging, revision)
        candidate = temporary / destination.name
        base = f"https://github.com/Suthankan1/codalume/blob/{revision}/editors/vscode/"
        subprocess.run(
            [
                "node",
                node_modules / "@vscode/vsce/vsce",
                "package",
                "--no-dependencies",
                "--pre-release",
                "--target",
                target,
                "--baseContentUrl",
                base,
                "--baseImagesUrl",
                base,
                "--out",
                candidate,
            ],
            cwd=staging,
            check=True,
            timeout=120,
        )
        verify_vsix(candidate, staging, target, version)
        with candidate.open("rb") as source, destination.open("xb") as result:
            shutil.copyfileobj(source, result)
    with sidecar.open("x", encoding="ascii") as checksum:
        checksum.write(f"{digest(destination)}  {destination.name}\n")
    return destination


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--source-revision", required=True)
    parser.add_argument("--out-dir", required=True, type=Path)
    parser.add_argument(
        "--baseline", action="store_true", help="Build a synthetic older version for upgrade tests."
    )
    args = parser.parse_args()
    print(build(args.archive, args.out_dir, args.source_revision, baseline=args.baseline))


if __name__ == "__main__":
    main()
