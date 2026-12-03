"""Build, verify, and retain a native standalone Codalume candidate."""

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import signal
import stat
import subprocess
import sys
import time
import zipfile
from collections.abc import Iterator
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory

from scripts.build_go_helper import _go_environment
from scripts.probe_standalone import _EXE, _INSTALLER, _build, _compare, _invoke

from codalume import __version__
from codalume.managed_cache import managed_target

_ROOT = Path(__file__).resolve().parents[1]
_LAUNCHER = f"codalume{_EXE}"
_METADATA = "candidate-manifest.json"
_MAX_FILES = 4_096
_MAX_BYTES = 256 * 1024 * 1024
_MAX_FILE_BYTES = 64 * 1024 * 1024
_SHA = re.compile(r"[0-9a-f]{64}")
_WINDOWS_DEVICES = frozenset(
    {
        "AUX",
        "CON",
        "NUL",
        "PRN",
        "CONIN$",
        "CONOUT$",
        *(f"{prefix}{digit}" for prefix in ("COM", "LPT") for digit in "123456789¹²³"),
    }
)
_GO_CANCEL = """package main
import (
  "os"
  "strconv"
  "time"
)

func main() {
  marker := os.Getenv("CODALUME_CANCEL_MARKER")
  if err := os.WriteFile(marker, []byte(strconv.Itoa(os.Getpid())), 0600); err != nil {
    panic(err)
  }
  for {
    time.Sleep(time.Second)
  }
}
"""


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _build_revision(expected: str) -> str:
    git_env = {
        key: value for key, value in os.environ.items() if not key.upper().startswith("GIT_")
    }
    revision = subprocess.check_output(
        ["git", "rev-parse", "HEAD"],
        cwd=_ROOT,
        env=git_env,
        text=True,
        timeout=10,
    ).strip()
    if re.fullmatch(r"[0-9a-f]{40}", expected) is None or revision != expected:
        raise RuntimeError("The checkout does not match the requested source revision.")
    changes = subprocess.check_output(
        ["git", "-c", "core.fsmonitor=false", "status", "--porcelain", "--untracked-files=no"],
        cwd=_ROOT,
        env=git_env,
        timeout=10,
    )
    if changes:
        raise RuntimeError("The standalone build requires committed source files.")
    return revision


def _bundle_files(root: Path) -> Iterator[tuple[str, Path]]:
    def walk(path: Path, relative: PurePosixPath, parents: tuple[Path, ...]):
        physical = path.resolve(strict=True)
        if not physical.is_relative_to(root) or physical in parents or len(parents) > 24:
            raise RuntimeError("The built bundle contains an unsafe link or directory.")
        if physical.is_dir():
            for child in sorted(physical.iterdir()):
                yield from walk(child, relative / child.name, (*parents, physical))
        elif physical.is_file():
            yield relative.as_posix(), physical
        else:
            raise RuntimeError("The built bundle contains a non-regular file.")

    yield from walk(root, PurePosixPath(), ())


def _safe_name(name: str) -> bool:
    path = PurePosixPath(name)
    return (
        not path.is_absolute()
        and bool(path.parts)
        and len(path.parts) <= 24
        and path.as_posix() == name
        and all(
            part not in {"..", "."}
            and len(part) <= 255
            and part.isprintable()
            and not any(char in part for char in '\\:<>|?*"')
            and not part.endswith((".", " "))
            and part.split(".", 1)[0].rstrip(" ").upper() not in _WINDOWS_DEVICES
            for part in path.parts
        )
    )


def package_bundle(root: Path, archive: Path, revision: str, dependencies: list[dict]) -> Path:
    """Write a portable ZIP, a file manifest and a detached SHA-256 sidecar."""
    root = root.resolve(strict=True)
    inventory = []
    seen = {_METADATA.casefold()}
    total = 0
    with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED) as bundle:
        for name, path in _bundle_files(root):
            if not _safe_name(name) or name.casefold() in seen or len(seen) >= _MAX_FILES:
                raise RuntimeError(
                    "The standalone bundle contains an invalid or duplicate ZIP path."
                )
            seen.add(name.casefold())
            info = path.stat()
            total += info.st_size
            if info.st_size > _MAX_FILE_BYTES or total > _MAX_BYTES:
                raise RuntimeError("The standalone bundle exceeds its size limit.")
            mode = 0o755 if name == _LAUNCHER or info.st_mode & stat.S_IXUSR else 0o644
            inventory.append(
                {"path": name, "sha256": digest(path), "size": info.st_size, "mode": mode}
            )
            entry = zipfile.ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = (stat.S_IFREG | mode) << 16
            entry.compress_type = zipfile.ZIP_DEFLATED
            with path.open("rb") as source, bundle.open(entry, "w") as destination:
                shutil.copyfileobj(source, destination, length=64 * 1024)
        manifest = {
            "schema_version": 1,
            "source_revision": revision,
            "version": __version__,
            "target": managed_target().value,
            "python_version": platform.python_version(),
            "packager": _INSTALLER,
            "dependencies": dependencies,
            "files": inventory,
        }
        entry = zipfile.ZipInfo(_METADATA)
        entry.external_attr = (stat.S_IFREG | 0o644) << 16
        bundle.writestr(entry, json.dumps(manifest, indent=2) + "\n")
    sidecar = archive.with_suffix(".sha256")
    with sidecar.open("x", encoding="ascii") as output:
        output.write(f"{digest(archive)}  {archive.name}\n")
    return sidecar


def verify_bundle(archive: Path, sidecar: Path, destination: Path, revision: str) -> Path:
    """Validate the archive and its file inventory before starting any bundled executable."""
    if sidecar.stat().st_size > 512 or archive.stat().st_size > _MAX_BYTES:
        raise RuntimeError("The standalone archive or checksum is too large.")
    expected = sidecar.read_text(encoding="ascii").split()
    if expected != [digest(archive), archive.name]:
        raise RuntimeError("The standalone archive failed SHA-256 verification.")
    with zipfile.ZipFile(archive) as bundle:
        entries = bundle.infolist()
        if (
            len(entries) > _MAX_FILES
            or len({e.orig_filename.casefold() for e in entries}) != len(entries)
            or sum(e.file_size for e in entries) > _MAX_BYTES
            or any(
                not _safe_name(e.orig_filename)
                or not stat.S_ISREG(e.external_attr >> 16)
                or e.flag_bits & 1
                or e.file_size > _MAX_FILE_BYTES
                for e in entries
            )
        ):
            raise RuntimeError("The standalone ZIP contains an unsafe or unsupported member.")
        metadata = bundle.getinfo(_METADATA)
        if metadata.file_size > 2 * 1024 * 1024:
            raise RuntimeError("The standalone manifest is too large.")
        manifest = json.loads(bundle.read(metadata))
        if (
            re.fullmatch(r"[0-9a-f]{40}", revision) is None
            or manifest["schema_version"] != 1
            or manifest["source_revision"] != revision
            or manifest["version"] != __version__
            or manifest["target"] != managed_target().value
            or not manifest["dependencies"]
        ):
            raise RuntimeError(
                "The standalone candidate identity does not match the requested build."
            )
        files = {record["path"]: record for record in manifest["files"]}
        if len(files) != len(manifest["files"]) or set(files) != set(bundle.namelist()) - {
            _METADATA
        }:
            raise RuntimeError("The standalone file inventory and ZIP entries differ.")
        if not {_LAUNCHER, "LICENSE-Codalume.txt", "LICENSE-CPython.txt"} <= files.keys():
            raise RuntimeError("The standalone bundle lacks its launcher or license notices.")
        for name, record in files.items():
            entry = bundle.getinfo(name)
            if (
                record["mode"] not in {0o644, 0o755}
                or entry.file_size != record["size"]
                or _SHA.fullmatch(record["sha256"]) is None
            ):
                raise RuntimeError("The standalone file inventory contains invalid metadata.")
            target = destination.joinpath(*PurePosixPath(name).parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            with bundle.open(entry) as source, target.open("xb") as output:
                shutil.copyfileobj(source, output, length=64 * 1024)
            if target.stat().st_size != record["size"] or digest(target) != record["sha256"]:
                raise RuntimeError("An extracted standalone file failed SHA-256 verification.")
            target.chmod(record["mode"])
    return destination / _LAUNCHER


def _verify_signing(launcher: Path) -> None:
    if sys.platform == "darwin":
        subprocess.run(["codesign", "--verify", "--strict", str(launcher)], check=True, timeout=30)
        identity = subprocess.run(
            ["codesign", "--display", "--verbose=4", str(launcher)],
            check=True,
            capture_output=True,
            timeout=30,
        )
        if b"Authority=Developer ID Application:" not in identity.stderr:
            raise RuntimeError("The macOS launcher requires a Developer ID Application signature.")
        assessment = subprocess.run(
            ["spctl", "--assess", "--type", "execute", "--verbose=2", str(launcher)],
            env={**os.environ, "LC_ALL": "C"},
            check=True,
            capture_output=True,
            timeout=60,
        )
        if b"source=Notarized Developer ID" not in assessment.stdout + assessment.stderr:
            raise RuntimeError("The macOS launcher requires a notarized Developer ID assessment.")
    elif os.name == "nt":
        command = (
            "$signature = Get-AuthenticodeSignature -LiteralPath $env:CODALUME_SIGNED_LAUNCHER; "
            "if ($signature.Status -ne 'Valid' -or -not $signature.TimeStamperCertificate) "
            "{ exit 1 }"
        )
        subprocess.run(
            ["pwsh", "-NoProfile", "-NonInteractive", "-Command", command],
            env={**os.environ, "CODALUME_SIGNED_LAUNCHER": str(launcher)},
            check=True,
            timeout=60,
        )


def _dependency_inventory(wheel: Path) -> list[dict]:
    probe = """import importlib.metadata as m, json
rows = []
for p in m.distributions():
    rows.append(dict(name=p.metadata['Name'], version=p.version,
                     license=p.metadata.get('License-Expression') or p.metadata.get('License'),
                     notices=list(p.metadata.get_all('License-File') or ())))
print(json.dumps(sorted(rows, key=lambda x: x['name'].lower())))
"""
    return json.loads(
        subprocess.check_output([wheel.with_name(f"python{_EXE}"), "-c", probe], timeout=15)
    )


def _exited(pid: int) -> bool:
    if os.name == "nt":
        result = subprocess.check_output(
            ["tasklist", "/FO", "CSV", "/NH", "/FI", f"PID eq {pid}"], timeout=5
        )
        return f'"{pid}"'.encode() not in result
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    return False


def _cancel_native(launcher: Path, work: Path, env: dict[str, str]) -> None:
    fixture, tools = work / "cancel-fixture", work / "cancel-tools"
    fixture.mkdir()
    tools.mkdir()
    source = tools / "probe.go"
    source.write_text(_GO_CANCEL, encoding="utf-8")
    marker = tools / "started"
    executable = tools / f"codalume-go-readability{_EXE}"
    go_env = _go_environment(tools / "go-cache", managed_target())
    subprocess.run(
        ["go", "build", "-trimpath", "-o", executable, source], env=go_env, check=True, timeout=150
    )
    (fixture / "fixture.go").write_text("package sample\n", encoding="ascii")
    command = [launcher, "readability", ".", "--language=go", "--max-parameters=1"]
    pid = None
    with subprocess.Popen(
        command,
        cwd=fixture,
        env={**env, "PATH": str(tools), "CODALUME_CANCEL_MARKER": str(marker)},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    ) as process:
        try:
            deadline = time.monotonic() + 10
            while pid is None:
                if marker.exists() and (value := marker.read_text(encoding="ascii")):
                    pid = int(value)
                elif process.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError(
                        "The standalone cancellation fixture did not start a native child."
                    )
                else:
                    time.sleep(0.02)
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/PID", str(process.pid), "/T", "/F"], check=True, timeout=10
                )
            else:
                process.send_signal(signal.SIGINT)
            if process.wait(timeout=10) == 0:
                raise RuntimeError("The cancelled standalone command reported success.")
            deadline = time.monotonic() + 5
            while not _exited(pid):
                if time.monotonic() >= deadline:
                    raise RuntimeError("The standalone command left a native child running.")
                time.sleep(0.05)
        finally:
            if process.poll() is None:
                process.kill()
            if pid is not None and not _exited(pid):
                os.kill(pid, signal.SIGTERM)


def build(output: Path, revision: str) -> None:
    revision = _build_revision(revision)
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="codalume-standalone-") as directory:
        work = Path(directory).resolve()
        packaged, wheel = _build(work, "onedir")
        archive = output / f"codalume-{__version__}-{revision[:12]}-{managed_target()}.zip"
        sidecar = package_bundle(packaged.parent, archive, revision, _dependency_inventory(wheel))
        launcher = verify_bundle(archive, sidecar, work / "extracted", revision)
        fixture, empty_path = work / "fixture", work / "empty-path"
        fixture.mkdir()
        empty_path.mkdir()
        env = {key: value for key, value in os.environ.items() if not key.startswith("PYTHON")}
        env.update(
            PATH=str(empty_path), NO_COLOR="1", TERM="dumb", PYTHONUTF8="1", TYPER_USE_RICH="0"
        )
        _compare(launcher, wheel, fixture, env)
        _cancel_native(launcher, work, env)
        print(
            f"Verified {archive.name} with no Python on PATH and passed native child cancellation."
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-revision", required=True)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--out-dir", type=Path, help="Build and verify an unpublished candidate.")
    action.add_argument(
        "--verify-release", type=Path, help="Verify a signed candidate before promotion."
    )
    args = parser.parse_args()
    if args.out_dir is not None:
        build(args.out_dir, args.source_revision)
    else:
        archive = args.verify_release.resolve(strict=True)
        with TemporaryDirectory(prefix="codalume-promotion-check-") as directory:
            work = Path(directory).resolve()
            launcher = verify_bundle(
                archive, archive.with_suffix(".sha256"), work, args.source_revision
            )
            _verify_signing(launcher)
            empty_path = work / "empty-path"
            empty_path.mkdir()
            env = {key: value for key, value in os.environ.items() if not key.startswith("PYTHON")}
            env.update(PATH=str(empty_path), NO_COLOR="1")
            result = _invoke(launcher, ["--version"], work, env)
            if result.returncode or result.stdout.strip() != f"codalume {__version__}":
                raise RuntimeError("The verified standalone runtime could not start.")


if __name__ == "__main__":
    main()
