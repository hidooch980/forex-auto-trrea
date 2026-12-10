#!/usr/bin/env python3
"""Create an Ed25519-signed Meta_MGX_5 stable update manifest."""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
from pathlib import Path
from urllib.parse import urlsplit
import re

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", required=True, type=Path)
    parser.add_argument("--version", required=True)
    parser.add_argument("--minimum-version", required=True)
    parser.add_argument("--artifact-url", required=True)
    parser.add_argument("--private-key-b64", required=True)
    parser.add_argument("--public-key-b64", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if not args.exe.is_file() or args.exe.stat().st_size <= 0:
        raise SystemExit("Windows update executable is missing or empty")
    parsed_url = urlsplit(args.artifact_url)
    if (parsed_url.scheme != "https" or parsed_url.hostname != "github.com"
            or parsed_url.port not in (None, 443) or parsed_url.username
            or parsed_url.password or not parsed_url.path or parsed_url.fragment):
        raise SystemExit("artifact URL must use the approved GitHub HTTPS host")
    semver = re.compile(r"(0|[1-9][0-9]*)\\.(0|[1-9][0-9]*)\\.(0|[1-9][0-9]*)")
    if not semver.fullmatch(args.version) or not semver.fullmatch(args.minimum_version):
        raise SystemExit("versions must use MAJOR.MINOR.PATCH")
    if tuple(map(int, args.minimum_version.split("."))) > tuple(map(int, args.version.split("."))):
        raise SystemExit("minimum version cannot exceed release version")
    raw_key = base64.b64decode(args.private_key_b64, validate=True)
    if len(raw_key) != 32:
        raise SystemExit("Ed25519 private key must contain exactly 32 raw bytes")
    private_key = Ed25519PrivateKey.from_private_bytes(raw_key)
    expected_public = base64.b64decode(args.public_key_b64, validate=True)
    actual_public = private_key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    if len(expected_public) != 32 or actual_public != expected_public:
        raise SystemExit("configured Ed25519 public key does not match the release private key")
    payload = {
        "schema_version": 1,
        "product": "Meta_MGX_5",
        "channel": "stable",
        "version": args.version,
        "minimum_version": args.minimum_version,
        "artifact_url": args.artifact_url,
        "artifact_sha256": hashlib.sha256(args.exe.read_bytes()).hexdigest(),
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    signature = private_key.sign(canonical)
    payload["signature"] = base64.b64encode(signature).decode("ascii")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
