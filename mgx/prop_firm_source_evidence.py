"""Offline archive and integrity verification for manually imported source documents.

Files stay under a caller-selected local evidence root. SHA-256 proves byte
integrity relative to import time, not publisher authenticity or legal validity.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ARCHIVE_SCHEMA = "mgx.prop-source-evidence-manifest.v1"
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class SourceEvidenceError(ValueError):
    """Unsafe path, invalid evidence, or integrity failure."""


def _hash_file(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _safe_root(root: str | Path) -> Path:
    raw = Path(root).expanduser()
    if raw.exists() and raw.is_symlink():
        raise SourceEvidenceError("evidence_root_must_not_be_symlink")
    raw.mkdir(parents=True, exist_ok=True)
    resolved = raw.resolve(strict=True)
    if not resolved.is_dir():
        raise SourceEvidenceError("evidence_root_must_be_directory")
    return resolved


def _safe_source(source: str | Path, root: Path) -> Path:
    raw = Path(source).expanduser()
    if raw.is_symlink():
        raise SourceEvidenceError("source_document_must_not_be_symlink")
    try:
        resolved = raw.resolve(strict=True)
        resolved.relative_to(root)
    except ValueError:
        pass
    except OSError as exc:
        raise SourceEvidenceError("source_document_missing_or_unreadable") from exc
    else:
        raise SourceEvidenceError("source_document_must_be_outside_evidence_root")
    if not resolved.is_file():
        raise SourceEvidenceError("source_document_must_be_regular_file")
    return resolved


def _safe_ref(source_ref: str, root: Path) -> Path:
    if not isinstance(source_ref, str) or not source_ref.strip():
        raise SourceEvidenceError("source_document_ref_required")
    rel = Path(source_ref)
    if rel.is_absolute() or any(part in ("", ".", "..") for part in rel.parts):
        raise SourceEvidenceError("source_document_ref_must_be_safe_relative_path")
    candidate = root.joinpath(rel)
    try:
        resolved = candidate.resolve(strict=True)
        resolved.relative_to(root)
    except (OSError, ValueError) as exc:
        raise SourceEvidenceError("source_document_missing_or_outside_evidence_root") from exc
    # Reject symlinks in every existing component, even if they resolve inside root.
    current = root
    for part in rel.parts:
        current = current / part
        if current.is_symlink():
            raise SourceEvidenceError("source_document_ref_must_not_use_symlinks")
    if not resolved.is_file():
        raise SourceEvidenceError("source_document_ref_must_be_regular_file")
    return resolved


def archive_source_document(
    source_path: str | Path,
    evidence_root: str | Path,
) -> dict[str, Any]:
    """Copy one source document into the local archive without overwriting."""
    root = _safe_root(evidence_root)
    source = _safe_source(source_path, root)
    digest, size = _hash_file(source)
    raw_name = re.sub(r"[^A-Za-z0-9._-]+", "_", source.name).strip("._")
    safe_name = raw_name[:100] or "source-document"
    archive_dir = root / "archive"
    archive_dir.mkdir(mode=0o700, exist_ok=True)
    if archive_dir.is_symlink() or archive_dir.resolve(strict=True) != archive_dir:
        raise SourceEvidenceError("archive_directory_must_not_be_symlink")
    filename = f"{digest}_{safe_name}"
    destination = archive_dir / filename
    manifest_path = archive_dir / f"{filename}.manifest.json"
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    descriptor = None
    created_destination = False
    created_manifest = False
    try:
        descriptor = os.open(destination, flags, 0o600)
        created_destination = True
        with os.fdopen(descriptor, "wb") as target, source.open("rb") as original:
            descriptor = None
            shutil.copyfileobj(original, target, length=1024 * 1024)
            target.flush()
            os.fsync(target.fileno())
        copied_hash, copied_size = _hash_file(destination)
        if copied_hash != digest or copied_size != size:
            destination.unlink(missing_ok=True)
            raise SourceEvidenceError("archived_source_integrity_mismatch")
        manifest = {
            "schema_version": ARCHIVE_SCHEMA,
            "source_document_ref": f"archive/{filename}",
            "sha256": digest,
            "size_bytes": size,
            "archived_at_utc": _utc_now(),
            "execution_allowed": False,
        }
        manifest_bytes = (json.dumps(manifest, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        manifest_fd = os.open(manifest_path, flags, 0o600)
        created_manifest = True
        with os.fdopen(manifest_fd, "wb") as stream:
            stream.write(manifest_bytes)
            stream.flush()
            os.fsync(stream.fileno())
    except FileExistsError as exc:
        if created_destination:
            destination.unlink(missing_ok=True)
        raise SourceEvidenceError("archive_destination_already_exists_no_overwrite") from exc
    except Exception:
        if created_destination:
            destination.unlink(missing_ok=True)
        if created_manifest:
            manifest_path.unlink(missing_ok=True)
        raise
    finally:
        if descriptor is not None:
            os.close(descriptor)
    return {
        "source_document_ref": f"archive/{filename}",
        "sha256": digest,
        "size_bytes": size,
        "manifest_path": str(manifest_path),
        "execution_allowed": False,
    }


def verify_source_document(
    source_document_ref: str,
    evidence_root: str | Path,
    expected_sha256: str,
) -> dict[str, Any]:
    """Verify an archived file against the SHA-256 recorded at import."""
    if not isinstance(expected_sha256, str) or not _SHA256_RE.fullmatch(expected_sha256.lower()):
        raise SourceEvidenceError("expected_sha256_must_be_64_hex_characters")
    root = _safe_root(evidence_root)
    source = _safe_ref(source_document_ref, root)
    actual_hash, size = _hash_file(source)
    if actual_hash != expected_sha256.lower():
        raise SourceEvidenceError("source_document_hash_mismatch")
    return {
        "valid": True,
        "source_document_ref": source_document_ref,
        "sha256": actual_hash,
        "size_bytes": size,
        "execution_allowed": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="MGX local source-evidence archive")
    sub = parser.add_subparsers(dest="command", required=True)
    archive = sub.add_parser("archive", help="copy a manually supplied document into local evidence storage")
    archive.add_argument("--source", required=True)
    archive.add_argument("--evidence-root", required=True)
    verify = sub.add_parser("verify", help="verify archived source bytes against an expected SHA-256")
    verify.add_argument("--source-ref", required=True)
    verify.add_argument("--evidence-root", required=True)
    verify.add_argument("--sha256", required=True)
    args = parser.parse_args()
    try:
        result = (
            archive_source_document(args.source, args.evidence_root)
            if args.command == "archive"
            else verify_source_document(args.source_ref, args.evidence_root, args.sha256)
        )
    except (OSError, SourceEvidenceError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
