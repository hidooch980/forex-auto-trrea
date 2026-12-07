#!/usr/bin/env python3
"""Create a hash-locked requirements file from the exact wheelhouse used by CI."""
from __future__ import annotations

import hashlib
import re
import sys
from collections import defaultdict
from pathlib import Path


def normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def main() -> int:
    if len(sys.argv) != 2:
        raise SystemExit("usage: generate_ci_hash_lock.py WHEELHOUSE")
    wheelhouse = Path(sys.argv[1])
    wheels = sorted(wheelhouse.glob("*.whl"))
    if not wheels:
        raise SystemExit("wheelhouse_contains_no_wheels")

    print("# Linux x86_64 / CPython 3.11 CI wheel lock. Every artifact is SHA-256 pinned.")
    print("# Install only with pip --require-hashes and --only-binary=:all:.")
    hashes: dict[tuple[str, str], list[str]] = defaultdict(list)
    for wheel in wheels:
        parts = wheel.name.split("-")
        if len(parts) < 5:
            raise SystemExit(f"invalid_wheel_filename:{wheel.name}")
        name, version = normalize(parts[0]), parts[1]
        digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
        hashes[(name, version)].append(digest)

    for (name, version), digests in sorted(hashes.items()):
        unique = sorted(set(digests))
        print(f"{name}=={version} \\")
        for index, digest in enumerate(unique):
            suffix = " \\" if index < len(unique) - 1 else ""
            print(f"    --hash=sha256:{digest}{suffix}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
