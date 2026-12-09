"""Offline intake and integrity verification for original MT5 broker exports.

The original export is archived byte-for-byte before normalization. SHA-256
proves byte identity after intake, not broker authenticity or export completeness.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
import re
from typing import Any

SCHEMA = "mgx.mt5-raw-export-evidence.v1"
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


class ExportEvidenceError(ValueError):
    """Invalid metadata, unsafe path, or evidence-integrity failure."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _hash_file(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def _parse_aware(value: str, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ExportEvidenceError(f"{field}_required")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ExportEvidenceError(f"{field}_must_be_iso8601") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ExportEvidenceError(f"{field}_must_include_timezone")
    return parsed


def _metadata(metadata: dict[str, Any]) -> dict[str, str]:
    required = (
        "export_format", "account", "server", "currency", "period_start",
        "period_end", "timezone", "exported_at", "operator_label",
        "normalization_mapping_version",
    )
    if not isinstance(metadata, dict):
        raise ExportEvidenceError("metadata_must_be_object")
    result: dict[str, str] = {}
    for field in required:
        value = metadata.get(field)
        if not isinstance(value, str) or not value.strip():
            raise ExportEvidenceError(f"{field}_required")
        result[field] = value.strip()
    start = _parse_aware(result["period_start"], "period_start")
    end = _parse_aware(result["period_end"], "period_end")
    _parse_aware(result["exported_at"], "exported_at")
    if end < start:
        raise ExportEvidenceError("period_end_before_period_start")
    return result


def _safe_root(value: str | Path) -> Path:
    raw = Path(value).expanduser()
    if raw.exists() and raw.is_symlink():
        raise ExportEvidenceError("evidence_root_must_not_be_symlink")
    raw.mkdir(parents=True, exist_ok=True)
    root = raw.resolve(strict=True)
    if not root.is_dir():
        raise ExportEvidenceError("evidence_root_must_be_directory")
    return root


def archive_raw_mt5_export(
    source_path: str | Path, evidence_root: str | Path, metadata: dict[str, Any],
) -> dict[str, Any]:
    """Archive an unmodified export and a scope/provenance manifest; never overwrite."""
    details = _metadata(metadata)
    root = _safe_root(evidence_root)
    source_raw = Path(source_path).expanduser()
    if source_raw.is_symlink():
        raise ExportEvidenceError("source_must_not_be_symlink")
    try:
        source = source_raw.resolve(strict=True)
    except OSError as exc:
        raise ExportEvidenceError("source_missing_or_unreadable") from exc
    try:
        source.relative_to(root)
    except ValueError:
        pass
    else:
        raise ExportEvidenceError("source_must_be_outside_evidence_root")
    if not source.is_file():
        raise ExportEvidenceError("source_must_be_regular_file")

    digest, size = _hash_file(source)
    archive_dir = root / "mt5-raw-exports"
    archive_dir.mkdir(mode=0o700, exist_ok=True)
    if archive_dir.is_symlink() or archive_dir.resolve(strict=True) != archive_dir:
        raise ExportEvidenceError("archive_directory_must_not_be_symlink")
    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", source.name).strip("._")[:100] or "mt5-export"
    raw_name = f"{digest}_{safe_name}"
    raw_target = archive_dir / raw_name
    manifest_target = archive_dir / f"{raw_name}.manifest.json"
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    raw_created = False
    manifest_created = False
    try:
        fd = os.open(raw_target, flags, 0o600)
        raw_created = True
        with os.fdopen(fd, "wb") as target, source.open("rb") as original:
            while chunk := original.read(1024 * 1024):
                target.write(chunk)
            target.flush()
            os.fsync(target.fileno())
        copied_hash, copied_size = _hash_file(raw_target)
        if copied_hash != digest or copied_size != size:
            raise ExportEvidenceError("archived_raw_export_integrity_mismatch")
        manifest = {
            "schema": SCHEMA,
            "original_filename": source.name,
            "raw_export_ref": f"mt5-raw-exports/{raw_name}",
            "raw_sha256": digest,
            "raw_size_bytes": size,
            "archived_at_utc": _utc_now(),
            "metadata": details,
            "normalization": {
                "status": "NOT_PERFORMED",
                "mapping_version": details["normalization_mapping_version"],
                "normalized_file_sha256": None,
            },
            "authenticity": "NOT_VERIFIED",
            "completeness": "NOT_VERIFIED",
            "execution_allowed": False,
        }
        payload = (json.dumps(manifest, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        fd = os.open(manifest_target, flags, 0o600)
        manifest_created = True
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
    except FileExistsError as exc:
        if raw_created:
            raw_target.unlink(missing_ok=True)
        raise ExportEvidenceError("archive_destination_already_exists_no_overwrite") from exc
    except Exception:
        if raw_created:
            raw_target.unlink(missing_ok=True)
        if manifest_created:
            manifest_target.unlink(missing_ok=True)
        raise
    return {
        "raw_export_ref": f"mt5-raw-exports/{raw_name}",
        "manifest_path": str(manifest_target),
        "raw_sha256": digest,
        "raw_size_bytes": size,
        "authenticity": "NOT_VERIFIED",
        "completeness": "NOT_VERIFIED",
        "execution_allowed": False,
    }


def verify_raw_mt5_export(
    evidence_root: str | Path, manifest_path: str | Path,
) -> dict[str, Any]:
    """Verify archived bytes and manifest consistency; does not authenticate publisher."""
    root = _safe_root(evidence_root)
    manifest_raw = Path(manifest_path)
    if manifest_raw.is_absolute() or any(part in ("", ".", "..") for part in manifest_raw.parts):
        raise ExportEvidenceError("manifest_path_must_be_safe_relative")
    current = root
    for part in manifest_raw.parts:
        current = current / part
        if current.is_symlink():
            raise ExportEvidenceError("manifest_path_must_not_use_symlinks")
    try:
        manifest_file = current.resolve(strict=True)
        manifest_file.relative_to(root)
        manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        raise ExportEvidenceError("manifest_missing_invalid_or_outside_root") from exc
    if not isinstance(manifest, dict) or manifest.get("schema") != SCHEMA:
        raise ExportEvidenceError("manifest_schema_invalid")
    ref = manifest.get("raw_export_ref")
    digest = manifest.get("raw_sha256")
    size_expected = manifest.get("raw_size_bytes")
    if not isinstance(ref, str) or not isinstance(digest, str) or not _SHA256.fullmatch(digest):
        raise ExportEvidenceError("manifest_raw_reference_or_hash_invalid")
    if not isinstance(size_expected, int) or isinstance(size_expected, bool) or size_expected < 0:
        raise ExportEvidenceError("manifest_raw_size_invalid")
    raw_ref = Path(ref)
    if raw_ref.is_absolute() or any(part in ("", ".", "..") for part in raw_ref.parts):
        raise ExportEvidenceError("raw_export_ref_must_be_safe_relative")
    raw_file = root / raw_ref
    current = root
    for part in raw_ref.parts:
        current = current / part
        if current.is_symlink():
            raise ExportEvidenceError("raw_export_ref_must_not_use_symlinks")
    try:
        raw_file = raw_file.resolve(strict=True)
        raw_file.relative_to(root)
    except (OSError, ValueError) as exc:
        raise ExportEvidenceError("raw_export_missing_or_outside_root") from exc
    if not raw_file.is_file():
        raise ExportEvidenceError("raw_export_must_be_regular_file")
    actual_hash, actual_size = _hash_file(raw_file)
    if actual_hash != digest or actual_size != size_expected:
        raise ExportEvidenceError("raw_export_hash_or_size_mismatch")
    details = _metadata(manifest.get("metadata"))
    normalization = manifest.get("normalization")
    if not isinstance(normalization, dict) or normalization.get("status") != "NOT_PERFORMED":
        raise ExportEvidenceError("unexpected_normalization_state")
    if normalization.get("mapping_version") != details["normalization_mapping_version"]:
        raise ExportEvidenceError("normalization_mapping_version_mismatch")
    if normalization.get("normalized_file_sha256") is not None:
        raise ExportEvidenceError("unexpected_normalized_file_hash")
    return {
        "valid": True,
        "raw_export_ref": ref,
        "raw_sha256": actual_hash,
        "raw_size_bytes": actual_size,
        "metadata": details,
        "authenticity": "NOT_VERIFIED",
        "completeness": "NOT_VERIFIED",
        "execution_allowed": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    archive = sub.add_parser("archive")
    archive.add_argument("--source", required=True)
    archive.add_argument("--evidence-root", required=True)
    archive.add_argument("--metadata-json", required=True, help="Path to operator-authored metadata JSON")
    verify = sub.add_parser("verify")
    verify.add_argument("--evidence-root", required=True)
    verify.add_argument("--manifest", required=True, help="Manifest path relative to evidence root")
    args = parser.parse_args()
    try:
        if args.command == "archive":
            metadata = json.loads(Path(args.metadata_json).read_text(encoding="utf-8"))
            result = archive_raw_mt5_export(args.source, args.evidence_root, metadata)
        else:
            result = verify_raw_mt5_export(args.evidence_root, args.manifest)
    except (OSError, json.JSONDecodeError, ExportEvidenceError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
