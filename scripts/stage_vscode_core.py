"""Place a verified native standalone candidate in a VS Code extension bundle."""

import argparse
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from scripts.build_standalone_candidate import _METADATA, verify_bundle

from codalume.managed_cache import managed_target


def stage(archive: Path, extension: Path, revision: str) -> None:
    target = managed_target().value
    cores = extension.resolve(strict=True) / "cores"
    cores.mkdir(exist_ok=True)
    if cores.is_symlink() or cores.resolve(strict=True) != cores:
        raise RuntimeError("The extension core staging directory must be a real local directory.")
    destination = cores / target
    pin_path = cores / f"{target}.json"
    if any(path.exists() or path.is_symlink() for path in (destination, pin_path)):
        raise RuntimeError("The extension already has a staged core for this platform.")
    with TemporaryDirectory(prefix="codalume-stage-", dir=cores) as directory:
        staging = Path(directory) / "core"
        verify_bundle(archive, archive.with_suffix(".sha256"), staging, revision)
        with ZipFile(archive) as bundle:
            manifest = bundle.read(_METADATA)
        metadata = json.loads(manifest)
        pin = {
            "sourceRevision": revision,
            "version": metadata["version"],
            "manifestSha256": hashlib.sha256(manifest).hexdigest(),
        }
        (staging / _METADATA).write_bytes(manifest)
        pending_pin = Path(directory) / "pin.json"
        pending_pin.write_text(json.dumps(pin, indent=2) + "\n", encoding="utf-8")
        staging.rename(destination)
        pending_pin.rename(pin_path)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--source-revision", required=True)
    parser.add_argument("--extension-dir", type=Path, default=Path("editors/vscode"))
    args = parser.parse_args()
    stage(args.archive, args.extension_dir, args.source_revision)


if __name__ == "__main__":
    main()
