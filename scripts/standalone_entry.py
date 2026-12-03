"""Start the standalone application with the host certificate store."""

import os
import sys
from pathlib import Path

from codalume.cli import app

_SYSTEM_CA_FILES = {
    "darwin": ("/etc/ssl/cert.pem",),
    "linux": (
        "/etc/ssl/certs/ca-certificates.crt",
        "/etc/pki/tls/certs/ca-bundle.crt",
        "/etc/ssl/cert.pem",
    ),
}


def _configure_tls_trust() -> None:
    candidates = _SYSTEM_CA_FILES.get(sys.platform)
    if not candidates or {"SSL_CERT_FILE", "SSL_CERT_DIR"} & os.environ.keys():
        return
    import ssl

    if ssl.get_default_verify_paths().cafile is not None:
        return
    for bundle in candidates:
        if Path(bundle).is_file():
            os.environ["SSL_CERT_FILE"] = bundle
            return


if __name__ == "__main__":
    if getattr(sys, "frozen", False):
        _configure_tls_trust()
    app()
