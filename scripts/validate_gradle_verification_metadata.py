#!/usr/bin/env python3
"""Fail closed when Gradle dependency-verification metadata is incomplete."""
from __future__ import annotations

import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


NAMESPACE = "{https://schema.gradle.org/dependency-verification}"


def main() -> int:
    if len(sys.argv) != 2:
        raise SystemExit("usage: validate_gradle_verification_metadata.py PATH")
    path = Path(sys.argv[1])
    if not path.is_file() or path.stat().st_size == 0:
        raise SystemExit("verification_metadata_missing_or_empty")

    try:
        root = ET.parse(path).getroot()
    except ET.ParseError as exc:
        raise SystemExit(f"verification_metadata_invalid_xml:{exc}") from exc

    if root.tag != f"{NAMESPACE}verification-metadata":
        raise SystemExit("verification_metadata_unexpected_root")

    configuration = root.find(f"{NAMESPACE}configuration")
    if configuration is None:
        raise SystemExit("verification_metadata_configuration_missing")
    verify_metadata = configuration.find(f"{NAMESPACE}verify-metadata")
    if verify_metadata is None or (verify_metadata.text or "").strip().lower() != "true":
        raise SystemExit("gradle_metadata_verification_must_be_enabled")

    components_parent = root.find(f"{NAMESPACE}components")
    if components_parent is None:
        raise SystemExit("verification_metadata_components_missing")

    components = components_parent.findall(f"{NAMESPACE}component")
    if not components:
        raise SystemExit("verification_metadata_has_no_components")

    coordinates: set[tuple[str, str, str]] = set()
    artifact_count = 0
    checksum_count = 0
    for component in components:
        coordinate = tuple(component.get(key, "").strip() for key in ("group", "name", "version"))
        if not all(coordinate):
            raise SystemExit("verification_metadata_component_coordinate_missing")
        if coordinate in coordinates:
            raise SystemExit("verification_metadata_duplicate_component")
        coordinates.add(coordinate)

        artifacts = component.findall(f"{NAMESPACE}artifact")
        if not artifacts:
            raise SystemExit("verification_metadata_component_has_no_artifacts")
        for artifact in artifacts:
            if not artifact.get("name", "").strip():
                raise SystemExit("verification_metadata_artifact_name_missing")
            hashes = artifact.findall(f"{NAMESPACE}sha256")
            if len(hashes) != 1:
                raise SystemExit("verification_metadata_artifact_requires_exactly_one_sha256")
            digest = hashes[0].get("value", "")
            if re.fullmatch(r"[0-9a-f]{64}", digest) is None:
                raise SystemExit("verification_metadata_invalid_sha256")
            artifact_count += 1
            checksum_count += 1

    print(
        "gradle_verification_metadata_valid "
        f"components={len(components)} artifacts={artifact_count} sha256={checksum_count}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
