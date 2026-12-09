"""Offline provenance binding between raw MT5 exports and normalized CSVs."""
from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime
from pathlib import Path
import re
from typing import Any

from mgx.mt5_export_evidence import (
    ExportEvidenceError, verify_raw_mt5_export,
)

SCHEMA = "mgx.mt5-normalization-evidence.v1"
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


class NormalizationEvidenceError(ValueError):
    """Invalid or inconsistent normalization provenance."""


def _hash_file(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def _safe_root(value: str | Path) -> Path:
    raw = Path(value).expanduser()
    if raw.exists() and raw.is_symlink():
        raise NormalizationEvidenceError("evidence_root_must_not_be_symlink")
    raw.mkdir(parents=True, exist_ok=True)
    root = raw.resolve(strict=True)
    if not root.is_dir():
        raise NormalizationEvidenceError("evidence_root_must_be_directory")
    return root


def archive_normalized_mt5_export(
    normalized_csv_path: str | Path,
    evidence_root: str | Path,
    raw_manifest_path: str | Path,
    transformation: dict[str, Any],
) -> dict[str, Any]:
    """Archive normalized CSV and bind its hash to a verified raw-export manifest."""
    root = _safe_root(evidence_root)
    raw_manifest = Path(raw_manifest_path)
    if raw_manifest.is_absolute() or any(p in ("", ".", "..") for p in raw_manifest.parts):
        raise NormalizationEvidenceError("raw_manifest_path_must_be_safe_relative")
    try:
        raw_verified = verify_raw_mt5_export(root, raw_manifest)
    except ExportEvidenceError as exc:
        raise NormalizationEvidenceError(f"raw_evidence_invalid:{exc}") from exc

    required = ("mapping_version", "transformation_description", "operator_label", "transformed_at")
    if not isinstance(transformation, dict):
        raise NormalizationEvidenceError("transformation_metadata_must_be_object")
    details: dict[str, str] = {}
    for field in required:
        value = transformation.get(field)
        if not isinstance(value, str) or not value.strip():
            raise NormalizationEvidenceError(f"{field}_required")
        details[field] = value.strip()
    try:
        transformed_at = datetime.fromisoformat(details["transformed_at"].replace("Z", "+00:00"))
    except ValueError as exc:
        raise NormalizationEvidenceError("transformed_at_must_be_iso8601") from exc
    if transformed_at.tzinfo is None or transformed_at.utcoffset() is None:
        raise NormalizationEvidenceError("transformed_at_must_include_timezone")
    if details["mapping_version"] != raw_verified["metadata"]["normalization_mapping_version"]:
        raise NormalizationEvidenceError("mapping_version_does_not_match_raw_manifest")
    if not details["transformation_description"]:
        raise NormalizationEvidenceError("transformation_description_required")

    source_raw = Path(normalized_csv_path).expanduser()
    if source_raw.is_symlink():
        raise NormalizationEvidenceError("normalized_source_must_not_be_symlink")
    try:
        source = source_raw.resolve(strict=True)
    except OSError as exc:
        raise NormalizationEvidenceError("normalized_source_missing_or_unreadable") from exc
    try:
        source.relative_to(root)
    except ValueError:
        pass
    else:
        raise NormalizationEvidenceError("normalized_source_must_be_outside_evidence_root")
    if not source.is_file():
        raise NormalizationEvidenceError("normalized_source_must_be_regular_file")

    digest, size = _hash_file(source)
    archive_dir = root / "mt5-normalized-exports"
    archive_dir.mkdir(mode=0o700, exist_ok=True)
    if archive_dir.is_symlink() or archive_dir.resolve(strict=True) != archive_dir:
        raise NormalizationEvidenceError("normalized_archive_directory_must_not_be_symlink")
    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", source.name).strip("._")[:100] or "normalized-deals.csv"
    file_name = f"{digest}_{safe_name}"
    target = archive_dir / file_name
    manifest_target = archive_dir / f"{file_name}.manifest.json"
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    file_created = False
    manifest_created = False
    try:
        fd = os.open(target, flags, 0o600)
        file_created = True
        with os.fdopen(fd, "wb") as output, source.open("rb") as original:
            while chunk := original.read(1024 * 1024):
                output.write(chunk)
            output.flush()
            os.fsync(output.fileno())
        copied_hash, copied_size = _hash_file(target)
        if copied_hash != digest or copied_size != size:
            raise NormalizationEvidenceError("normalized_archive_integrity_mismatch")
        raw_manifest_file = root / raw_manifest
        manifest = {
            "schema": SCHEMA,
            "normalized_export_ref": f"mt5-normalized-exports/{file_name}",
            "normalized_sha256": digest,
            "normalized_size_bytes": size,
            "raw_manifest_ref": raw_manifest.as_posix(),
            "raw_sha256": raw_verified["raw_sha256"],
            "raw_manifest_sha256": hashlib.sha256(raw_manifest_file.read_bytes()).hexdigest(),
            "raw_export_ref": raw_verified["raw_export_ref"],
            "scope": {
                key: raw_verified["metadata"][key]
                for key in ("account", "server", "currency", "period_start", "period_end", "timezone")
            },
            "transformation": details,
            "source_authenticity": "NOT_VERIFIED",
            "source_completeness": "NOT_VERIFIED",
            "mapping_accuracy": "NOT_INDEPENDENTLY_VERIFIED",
            "execution_allowed": False,
        }
        payload = (json.dumps(manifest, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        fd = os.open(manifest_target, flags, 0o600)
        manifest_created = True
        with os.fdopen(fd, "wb") as output:
            output.write(payload)
            output.flush()
            os.fsync(output.fileno())
    except FileExistsError as exc:
        if file_created:
            target.unlink(missing_ok=True)
        raise NormalizationEvidenceError("normalized_archive_destination_already_exists") from exc
    except Exception:
        if file_created:
            target.unlink(missing_ok=True)
        if manifest_created:
            manifest_target.unlink(missing_ok=True)
        raise
    return {
        "normalized_export_ref": f"mt5-normalized-exports/{file_name}",
        "manifest_path": str(manifest_target),
        "normalized_sha256": digest,
        "normalized_size_bytes": size,
        "raw_sha256": raw_verified["raw_sha256"],
        "execution_allowed": False,
    }


def verify_normalized_mt5_export(
    evidence_root: str | Path,
    normalization_manifest_path: str | Path,
) -> dict[str, Any]:
    """Verify normalized bytes, raw-manifest linkage, and declared scope."""
    root = _safe_root(evidence_root)
    manifest_rel = Path(normalization_manifest_path)
    if manifest_rel.is_absolute() or any(p in ("", ".", "..") for p in manifest_rel.parts):
        raise NormalizationEvidenceError("normalization_manifest_path_must_be_safe_relative")
    current = root
    for part in manifest_rel.parts:
        current = current / part
        if current.is_symlink():
            raise NormalizationEvidenceError("normalization_manifest_path_must_not_use_symlinks")
    try:
        manifest_file = current.resolve(strict=True)
        manifest_file.relative_to(root)
        manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        raise NormalizationEvidenceError("normalization_manifest_missing_invalid_or_outside_root") from exc
    if not isinstance(manifest, dict) or manifest.get("schema") != SCHEMA:
        raise NormalizationEvidenceError("normalization_manifest_schema_invalid")

    raw_ref = manifest.get("raw_manifest_ref")
    if not isinstance(raw_ref, str):
        raise NormalizationEvidenceError("raw_manifest_ref_required")
    try:
        raw_verified = verify_raw_mt5_export(root, raw_ref)
    except ExportEvidenceError as exc:
        raise NormalizationEvidenceError(f"raw_evidence_invalid:{exc}") from exc
    raw_manifest_file = root / raw_ref
    actual_raw_manifest_hash = hashlib.sha256(raw_manifest_file.read_bytes()).hexdigest()
    if actual_raw_manifest_hash != manifest.get("raw_manifest_sha256"):
        raise NormalizationEvidenceError("raw_manifest_hash_mismatch")
    if manifest.get("raw_sha256") != raw_verified["raw_sha256"]:
        raise NormalizationEvidenceError("raw_export_hash_link_mismatch")

    ref = manifest.get("normalized_export_ref")
    digest = manifest.get("normalized_sha256")
    size_expected = manifest.get("normalized_size_bytes")
    if not isinstance(ref, str) or not isinstance(digest, str) or not _SHA256.fullmatch(digest):
        raise NormalizationEvidenceError("normalized_reference_or_hash_invalid")
    if not isinstance(size_expected, int) or isinstance(size_expected, bool) or size_expected < 0:
        raise NormalizationEvidenceError("normalized_size_invalid")
    rel = Path(ref)
    if rel.is_absolute() or any(p in ("", ".", "..") for p in rel.parts):
        raise NormalizationEvidenceError("normalized_export_ref_must_be_safe_relative")
    current = root
    for part in rel.parts:
        current = current / part
        if current.is_symlink():
            raise NormalizationEvidenceError("normalized_export_ref_must_not_use_symlinks")
    try:
        normalized_file = current.resolve(strict=True)
        normalized_file.relative_to(root)
    except (OSError, ValueError) as exc:
        raise NormalizationEvidenceError("normalized_export_missing_or_outside_root") from exc
    if not normalized_file.is_file():
        raise NormalizationEvidenceError("normalized_export_must_be_regular_file")
    actual_hash, actual_size = _hash_file(normalized_file)
    if actual_hash != digest or actual_size != size_expected:
        raise NormalizationEvidenceError("normalized_export_hash_or_size_mismatch")

    transformation = manifest.get("transformation")
    if not isinstance(transformation, dict):
        raise NormalizationEvidenceError("transformation_metadata_invalid")
    mapping_version = transformation.get("mapping_version")
    if mapping_version != raw_verified["metadata"]["normalization_mapping_version"]:
        raise NormalizationEvidenceError("mapping_version_does_not_match_raw_manifest")
    expected_scope = {
        key: raw_verified["metadata"][key]
        for key in ("account", "server", "currency", "period_start", "period_end", "timezone")
    }
    if manifest.get("scope") != expected_scope:
        raise NormalizationEvidenceError("normalized_scope_does_not_match_raw_manifest")
    if manifest.get("source_authenticity") != "NOT_VERIFIED":
        raise NormalizationEvidenceError("source_authenticity_status_invalid")
    if manifest.get("source_completeness") != "NOT_VERIFIED":
        raise NormalizationEvidenceError("source_completeness_status_invalid")
    if manifest.get("mapping_accuracy") != "NOT_INDEPENDENTLY_VERIFIED":
        raise NormalizationEvidenceError("mapping_accuracy_status_invalid")
    return {
        "valid": True,
        "normalized_export_path": str(normalized_file),
        "normalized_export_ref": ref,
        "normalized_sha256": actual_hash,
        "normalized_size_bytes": actual_size,
        "raw_sha256": raw_verified["raw_sha256"],
        "raw_manifest_ref": raw_ref,
        "scope": expected_scope,
        "transformation": transformation,
        "source_authenticity": "NOT_VERIFIED",
        "source_completeness": "NOT_VERIFIED",
        "mapping_accuracy": "NOT_INDEPENDENTLY_VERIFIED",
        "execution_allowed": False,
    }
