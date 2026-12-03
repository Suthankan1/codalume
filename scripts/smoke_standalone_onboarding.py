"""Verify clean standalone setup, offline reuse and cache recovery on native runners."""

import argparse
import json
import os
import subprocess
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.build_standalone_candidate import verify_bundle

from codalume.managed_cache import locate_managed_cache, managed_target
from codalume.managed_install import installed_managed_tool
from codalume.managed_manifest import load_managed_manifest

_FORMAT = "--format=json-v1"
_LANGUAGES = ("python", "go", "java", "javascript", "typescript")
_HELPER = "codalume-go-readability"
_LOCAL_SCOPES = {"terraform:check", "csharp:check"}
_FILES = {
    "example.py": b"print(missing)\n",
    "example.go": b"package sample\nfunc Measure(a,b int){\n if a>0 {\n if b>0 {_=b}\n }\n}\n",
    "Sample.java": b"class Sample{int measure(){return 1;}}\n",
    "sample.js": b"let info={number:1};\n",
    "sample.ts": b"export const enabled:boolean=true;\n",
    "sample.tf": b'version="current"\n',
    "sample.cs": b"class Sample{}\n",
}


def _child_env(root: Path) -> dict[str, str]:
    home, temp, path = (root / name for name in ("home", "tmp", "empty-path"))
    for directory in (home, temp, path):
        directory.mkdir(mode=0o700)
    system_env = {
        key: value for key, value in os.environ.items() if key.upper() in {"SYSTEMROOT", "WINDIR"}
    }
    return {
        **system_env,
        "HOME": str(home),
        "USERPROFILE": str(home),
        "XDG_CACHE_HOME": str(home),
        "LOCALAPPDATA": str(home),
        "TMPDIR": str(temp),
        "TMP": str(temp),
        "TEMP": str(temp),
        "PATH": str(path),
        "NO_COLOR": "1",
    }


def _invoke(
    launcher: Path, workspace: Path, env: dict[str, str], args: list[str], expected: int
) -> tuple[dict, float]:
    start = time.monotonic()
    result = subprocess.run(
        [launcher, *args],
        cwd=workspace,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=420,
    )
    if result.returncode != expected:
        raise RuntimeError(
            f"{args!r} returned {result.returncode}: {result.stderr} {result.stdout}"
        )
    report = json.loads(result.stdout) if result.stdout.strip().startswith("{") else {}
    return report, time.monotonic() - start


def _coverage(report: dict) -> dict[str, str]:
    return {scope["id"]: scope["state"] for scope in report["result"]["coverage"]}


def run(archive: Path, revision: str, *, keep_evidence: Path | None) -> None:
    target = managed_target()
    temp_base = Path.home() if os.name == "nt" else None
    with TemporaryDirectory(prefix="codalume-onboarding-", dir=temp_base) as directory:
        root = Path(directory).resolve()
        launcher = verify_bundle(
            archive, archive.with_suffix(".sha256"), root / "standalone", revision
        )
        workspace = root / "workspace with spaces"
        workspace.mkdir()
        for name, contents in _FILES.items():
            (workspace / name).write_bytes(contents)
        env = _child_env(root)
        cache = locate_managed_cache(target=target, home=Path(env["HOME"]), environ=env)

        def invoke(*args: str, expected: int = 0) -> tuple[dict, float]:
            return _invoke(launcher, workspace, env, list(args), expected)

        initial, _ = invoke("status", _FORMAT, expected=2)
        cold, _ = invoke("analyze", _FORMAT, expected=2)
        cold_coverage = _coverage(cold)
        if (
            cold["result"]["outcome"] != "partial"
            or cold_coverage.get("python:readability") != "analyzed"
        ):
            raise RuntimeError("Cold analysis failed to report partial built-in coverage.")
        missing = {scope for scope, state in _coverage(initial).items() if state != "ready"}
        if missing != {f"{language}:check" for language in _LANGUAGES} | _LOCAL_SCOPES:
            raise RuntimeError("A fresh cache has unexpected availability.")
        scopes = [f"--language={language}" for language in _LANGUAGES]
        consent, _ = invoke("setup", *scopes, _FORMAT, expected=2)
        consent_states = {
            item["id"]: (item["state"], item.get("reason"), item["message"])
            for item in consent["result"]["coverage"]
        }
        if cache.directory.exists() or any(
            reason != "consent-required" for _, reason, _ in consent_states.values()
        ):
            raise RuntimeError(
                f"Unexpected unapproved setup state (cache created: {cache.directory.exists()}): "
                f"{consent_states!r}"
            )
        ready, setup_seconds = invoke("setup", *scopes, "--yes", _FORMAT)
        _, helper_seconds = invoke("setup", "--tool", _HELPER, "--yes", _FORMAT)
        completed, offline_seconds = invoke("setup", *scopes, "--offline", _FORMAT)
        invoke("setup", "--tool", _HELPER, "--offline", _FORMAT)
        if any(state != "ready" for state in (_coverage(ready) | _coverage(completed)).values()):
            raise RuntimeError("An approved tool was unavailable on the offline rerun.")
        analyzed, _ = invoke("analyze", _FORMAT, expected=2)
        coverage = _coverage(analyzed)
        unavailable = {scope for scope, state in coverage.items() if state != "analyzed"}
        if unavailable != _LOCAL_SCOPES or analyzed["result"]["outcome"] != "partial":
            raise RuntimeError(f"Unexpected post-setup coverage: {coverage!r}")
        codes = {row["code"] for row in analyzed["result"]["diagnostics"]["diagnostics"]}
        if not {"F821", "GO001", "JAVA001", "JS001", "TS001"} <= codes:
            raise RuntimeError(
                f"The cached adapters did not produce the expected findings: {codes!r}"
            )
        helper, _ = invoke(
            "readability",
            "--language=go",
            "--managed",
            "--max-parameters=1",
            "--max-function-lines=1",
            "--max-nesting=1",
            "--format=json-v2",
            expected=1,
        )
        if {row["code"] for row in helper["diagnostics"]} != {"GO002", "GO003", "GO004"}:
            raise RuntimeError("The standalone unzip or Go helper diagnostics differed.")

        binary = installed_managed_tool(cache, "ruff")
        if binary is None:
            raise RuntimeError("The verified Ruff artifact was not installed.")
        entry = binary.parent.parent
        activation = entry / "active"
        prior = activation.read_bytes()
        binary.write_bytes(b"invalid fixture bytes")
        after, _ = invoke("status", _FORMAT, expected=2)
        if not any(
            item["id"] == "python:check" and item.get("reason") == "integrity-failed"
            for item in after["result"]["coverage"]
        ):
            raise RuntimeError("A corrupt cache entry was reported as ready.")
        invoke("setup", "--tool", "ruff", "--offline", expected=2)
        # Preserve an unexpected staging file and refuse recovery before opening a transfer.
        pending = entry / ".pending"
        pending.mkdir(mode=0o700)
        sentinel = pending / "fixture-other-file"
        sentinel.write_bytes(b"must remain")
        invoke("cache", "update", "ruff", "--yes", expected=2)
        if activation.read_bytes() != prior or sentinel.read_bytes() != b"must remain":
            raise RuntimeError("A failed update replaced active or unrelated data.")
        sentinel.unlink()
        invoke("cache", "update", "ruff", "--yes")
        replacement = installed_managed_tool(cache, "ruff")
        if replacement is None or replacement == binary or activation.read_bytes() == prior:
            raise RuntimeError("Approved recovery did not activate a new verified generation.")
        invoke("setup", *scopes, "--offline", _FORMAT)
        if {path.name: path.read_bytes() for path in workspace.iterdir()} != _FILES:
            raise RuntimeError("A standalone onboarding operation changed the fixture workspace.")

        downloads = {item["tool"]: item["bytes"] for item in consent["extensions"]["downloads"]}
        pins = load_managed_manifest()
        downloads[_HELPER] = pins[_HELPER].artifacts[target].size
        if any(size != pins[tool].artifacts[target].size for tool, size in downloads.items()):
            raise RuntimeError("An onboarding download did not match the expected pinned volume.")
        report = {
            "target": target,
            "source_revision": revision,
            "initial_coverage": cold_coverage,
            "analysis_coverage": coverage,
            "initial_download_bytes": downloads,
            "setup_seconds": round(setup_seconds, 3),
            "helper_setup_seconds": round(helper_seconds, 3),
            "offline_setup_seconds": round(offline_seconds, 3),
            "manual_steps": ["Approve project tool setup", "Approve the optional Go helper"],
            "corruption_detected": True,
            "failed_update_preserved_activation": True,
            "approved_recovery": True,
            "source_files_unchanged": True,
        }
    rendered = json.dumps(report, indent=2) + "\n"
    print(rendered, end="")
    if keep_evidence is not None:
        keep_evidence.write_text(rendered, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--source-revision", required=True)
    parser.add_argument("--evidence", type=Path)
    args = parser.parse_args()
    run(args.archive.resolve(strict=True), args.source_revision, keep_evidence=args.evidence)


if __name__ == "__main__":
    main()
