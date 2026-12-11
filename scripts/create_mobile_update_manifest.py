#!/usr/bin/env python3
"""Create an RSA-signed MGX Mobile release manifest for GitHub Releases."""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import re
import subprocess
from pathlib import Path
from urllib.parse import urlsplit


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apk", required=True, type=Path)
    parser.add_argument("--version-name", required=True)
    parser.add_argument("--version-code", required=True, type=int)
    parser.add_argument("--minimum-version-code", required=True, type=int)
    parser.add_argument("--contract-version", required=True)
    parser.add_argument("--artifact-url", required=True)
    parser.add_argument("--private-key", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()

    if not args.apk.is_file() or args.apk.stat().st_size <= 0:
        raise SystemExit("signed APK is missing or empty")
    if not re.fullmatch(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)", args.version_name):
        raise SystemExit("version name must use MAJOR.MINOR.PATCH")
    if args.version_code <= 0 or args.minimum_version_code <= 0:
        raise SystemExit("version codes must be positive")
    if args.minimum_version_code > args.version_code:
        raise SystemExit("minimum version code cannot exceed release version code")
    parsed_url = urlsplit(args.artifact_url)
    if (parsed_url.scheme != "https" or parsed_url.hostname != "github.com"
            or parsed_url.port not in (None, 443) or parsed_url.username
            or parsed_url.password or not parsed_url.path or parsed_url.fragment):
        raise SystemExit("APK artifact URL must use the approved GitHub HTTPS host")

    key_info = subprocess.run(
        ["openssl", "pkey", "-in", str(args.private_key), "-text", "-noout"],
        capture_output=True, text=True,
    )
    if key_info.returncode != 0:
        raise SystemExit("manifest signing key must be a valid RSA private key")
    key_size = re.search(r"Private-Key:\\s*\\((\\d+)\\s+bit", key_info.stdout)
    if key_size is None or int(key_size.group(1)) != 3072:
        raise SystemExit("manifest signing key must be RSA-3072")

    payload = {
        "schema_version": 1,
        "product": "MGX_MOBILE",
        "application_id": "com.molido.mgxmobile",
        "channel": "stable",
        "version_name": args.version_name,
        "version_code": args.version_code,
        "minimum_version_code": args.minimum_version_code,
        "contract_version": args.contract_version,
        "artifact_url": args.artifact_url,
        "artifact_sha256": hashlib.sha256(args.apk.read_bytes()).hexdigest(),
        "signature_algorithm": "SHA256withRSA",
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    canonical_path = args.output.with_suffix(".canonical.json")
    signature_path = args.output.with_suffix(".sig")
    canonical_path.write_bytes(canonical)
    subprocess.run(
        ["openssl", "dgst", "-sha256", "-sign", str(args.private_key),
         "-out", str(signature_path), str(canonical_path)],
        check=True,
    )
    payload["signature"] = base64.b64encode(signature_path.read_bytes()).decode("ascii")
    args.output.write_text(
        json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    canonical_path.unlink(missing_ok=True)
    signature_path.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
