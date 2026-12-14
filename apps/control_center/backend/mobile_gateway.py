"""MGX Mobile LAN gateway: a separate TLS listener serving ONLY the phone routes.

Run on the Control Center PC (manually; nothing starts this automatically):

    python -m backend.mobile_gateway --host 192.168.1.20 --port 8443

* Binds to one private LAN address (never 0.0.0.0 and never a public IP).
  Overlay hosts (Tailscale 100.64.0.0/10, *.ts.net) need --allow-overlay and
  MGX_MOBILE_ALLOW_OVERLAY_HOST=true on the Control Center; off by default.
* Serves build_mobile_gateway_app(): pair/redeem, me, status, self-unpair.
  No owner/admin route exists on this listener.
* Uses a self-signed certificate that the phone pins through the QR (fp).
  The private key stays in the gateway directory (owner-only on POSIX).
* Writes a NON-SECRET mobile_gateway.json (host, port, fp) next to the pairing
  database so the Control Center can build QR codes without extra env vars.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import ipaddress
import json
import os
import ssl
from pathlib import Path

from . import mobile_pairing

CERT_NAME = "mobile_gateway_cert.pem"
KEY_NAME = "mobile_gateway_key.pem"


def cert_sha256_from_pem(pem_text: str) -> str:
    """SHA-256 (hex, lowercase) of the DER certificate, as pinned by the phone."""
    return hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem_text)).hexdigest()


def ensure_certificate(directory: Path, host: str) -> tuple[Path, Path]:
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    cert_path, key_path = directory / CERT_NAME, directory / KEY_NAME
    if cert_path.is_file() and key_path.is_file():
        return cert_path, key_path
    try:
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.x509.oid import NameOID
    except ImportError as exc:  # pragma: no cover - depends on the PC
        raise SystemExit("mobile_gateway_needs_cryptography: pip install cryptography") from exc
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "MGX Mobile Gateway")])
    try:
        san = x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address(host))])
    except ValueError:
        san = x509.SubjectAlternativeName([x509.DNSName(host)])
    now = _dt.datetime.now(_dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - _dt.timedelta(minutes=5))
            .not_valid_after(now + _dt.timedelta(days=825))
            .add_extension(san, critical=False)
            .sign(key, hashes.SHA256()))
    key_bytes = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                  serialization.NoEncryption())
    fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(key_bytes)
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return cert_path, key_path


def write_gateway_config(host: str, port: int, fp: str) -> Path:
    path = mobile_pairing.gateway_config_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.write_text(json.dumps({"host": host, "port": int(port), "fp": fp,
                                "note": "Non-secret LAN gateway coordinates for MGX Mobile QR pairing."}),
                    encoding="utf-8")
    return path


def validate_bind(host: str, port: int, allow_overlay: bool) -> None:
    if not mobile_pairing.is_lan_host(host, allow_overlay=allow_overlay):
        raise SystemExit("mobile_gateway_host_must_be_a_private_lan_address")
    if not 1024 <= int(port) <= 65535:
        raise SystemExit("mobile_gateway_port_must_be_1024_65535")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="MGX Mobile read-only LAN gateway (TLS)")
    parser.add_argument("--host", required=True, help="this PC's private LAN IP, e.g. 192.168.1.20")
    parser.add_argument("--port", type=int, default=8443)
    parser.add_argument("--cert-dir", default="")
    parser.add_argument("--allow-overlay", action="store_true",
                        help="allow a WireGuard/Tailscale overlay address (off by default)")
    args = parser.parse_args(argv)
    validate_bind(args.host, args.port, args.allow_overlay)
    cert_dir = Path(args.cert_dir).expanduser() if args.cert_dir else mobile_pairing.db_path().parent / "mobile_gateway"
    cert_path, key_path = ensure_certificate(cert_dir, args.host)
    fp = cert_sha256_from_pem(cert_path.read_text(encoding="ascii"))
    config = write_gateway_config(args.host, args.port, fp)
    print(f"MGX Mobile gateway https://{args.host}:{args.port} (read-only) cert_sha256={fp}")
    print(f"QR coordinates written to {config}")
    import sys
    repo_root = str(Path(__file__).resolve().parents[3])
    if repo_root not in sys.path:  # mobile_api imports the shared mgx package
        sys.path.append(repo_root)
    import uvicorn
    from .mobile_api import build_mobile_gateway_app
    uvicorn.run(build_mobile_gateway_app(), host=args.host, port=args.port,
                ssl_certfile=str(cert_path), ssl_keyfile=str(key_path),
                log_level="warning", access_log=False, proxy_headers=False, server_header=False)


if __name__ == "__main__":
    main()
