import os
import runpy
import ssl
from pathlib import Path
from types import SimpleNamespace

import pytest


@pytest.mark.parametrize("override", [None, "SSL_CERT_DIR", "SSL_CERT_FILE"])
def test_standalone_uses_system_ca_only_without_an_explicit_override(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, override: str | None
) -> None:
    root = Path(__file__).resolve().parents[2]
    configure = runpy.run_path(str(root / "scripts/standalone_entry.py"))["_configure_tls_trust"]
    ca_file = tmp_path / "system-bundle.pem"
    ca_file.touch()
    monkeypatch.setitem(configure.__globals__, "sys", SimpleNamespace(platform="darwin"))
    monkeypatch.setitem(configure.__globals__, "_SYSTEM_CA_FILES", {"darwin": (str(ca_file),)})
    monkeypatch.setattr(ssl, "get_default_verify_paths", lambda: SimpleNamespace(cafile=None))
    monkeypatch.delenv("SSL_CERT_FILE", raising=False)
    monkeypatch.delenv("SSL_CERT_DIR", raising=False)
    if override is not None:
        monkeypatch.setenv(override, "explicit-trust")

    configure()

    if override is None:
        assert os.environ["SSL_CERT_FILE"] == str(ca_file)
    else:
        assert os.environ[override] == "explicit-trust"
        if override == "SSL_CERT_DIR":
            assert "SSL_CERT_FILE" not in os.environ
