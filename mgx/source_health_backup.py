"""Verified offline backup and non-destructive restore for the source-health journal."""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import sqlite3
import tempfile

from mgx.source_health import PersistentSourceRegistry, SourceHealthError


class SourceHealthBackupError(ValueError):
    """Raised when a source-health backup cannot be safely created or restored."""


@dataclass(frozen=True)
class SourceHealthBackupReport:
    path: str
    event_count: int
    head_hash: str
    chain_valid: bool


def _validate_snapshot(path: Path) -> SourceHealthBackupReport:
    if not path.is_file():
        raise SourceHealthBackupError("backup_file_does_not_exist")
    try:
        with sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True) as conn:
            integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
            if integrity != "ok":
                raise SourceHealthBackupError("sqlite_integrity_check_failed")
            triggers = {
                row[0] for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='trigger'"
                ).fetchall()
            }
            if not {"source_events_no_update", "source_events_no_delete"}.issubset(triggers):
                raise SourceHealthBackupError("backup_missing_append_only_triggers")
            count = int(conn.execute("SELECT COUNT(*) FROM source_events").fetchone()[0])
            row = conn.execute(
                "SELECT event_hash FROM source_events ORDER BY sequence DESC LIMIT 1"
            ).fetchone()
            head = row[0] if row else "0" * 64
        registry = PersistentSourceRegistry(path)
        if not registry.verify():
            raise SourceHealthBackupError("source_health_hash_chain_invalid")
        with sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True) as conn:
            verified_count = int(conn.execute("SELECT COUNT(*) FROM source_events").fetchone()[0])
            row = conn.execute(
                "SELECT event_hash FROM source_events ORDER BY sequence DESC LIMIT 1"
            ).fetchone()
            verified_head = row[0] if row else "0" * 64
        if (verified_count, verified_head) != (count, head):
            raise SourceHealthBackupError("backup_metadata_changed_during_verification")
        return SourceHealthBackupReport(str(path), count, head, True)
    except SourceHealthBackupError:
        raise
    except (sqlite3.Error, SourceHealthError, OSError, ValueError) as exc:
        raise SourceHealthBackupError("backup_unreadable_or_invalid") from exc


def _publish_without_overwrite(temp: Path, target: Path) -> None:
    # Hard-link publication is atomic and fails if another writer created target.
    os.link(temp, target)
    temp.unlink()
    try:
        directory_fd = os.open(target.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    except OSError:
        pass


def create_verified_source_health_backup(
    registry: PersistentSourceRegistry, destination: str | Path
) -> SourceHealthBackupReport:
    """Create a consistent SQLite online-backup snapshot; never overwrite."""
    if not isinstance(registry, PersistentSourceRegistry):
        raise TypeError("registry_must_be_PersistentSourceRegistry")
    source = Path(registry.path).expanduser().resolve()
    target = Path(destination).expanduser().resolve()
    if source == target:
        raise SourceHealthBackupError("backup_destination_must_differ_from_live_registry")
    if target.exists():
        raise SourceHealthBackupError("backup_destination_exists_refusing_overwrite")
    if not source.is_file():
        raise SourceHealthBackupError("live_registry_file_missing")
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(
        prefix=f".{target.name}.", suffix=".tmp", dir=target.parent
    )
    os.close(fd)
    temp = Path(temp_name)
    try:
        source_conn = registry._connect()
        backup_conn = sqlite3.connect(temp)
        try:
            source_conn.backup(backup_conn)
        finally:
            backup_conn.close()
            source_conn.close()
        with temp.open("rb") as stream:
            os.fsync(stream.fileno())
        report = _validate_snapshot(temp)
        _publish_without_overwrite(temp, target)
        return SourceHealthBackupReport(
            str(target), report.event_count, report.head_hash, True
        )
    except Exception:
        temp.unlink(missing_ok=True)
        raise


def verify_source_health_backup(path: str | Path) -> SourceHealthBackupReport:
    """Verify SQLite integrity, append-only triggers and the complete event chain."""
    return _validate_snapshot(Path(path).expanduser().resolve())


def restore_verified_source_health_backup(
    backup_path: str | Path, destination: str | Path
) -> SourceHealthBackupReport:
    """Restore a verified source registry to a new file without overwriting."""
    source = Path(backup_path).expanduser().resolve()
    target = Path(destination).expanduser().resolve()
    if source == target:
        raise SourceHealthBackupError("restore_destination_must_differ_from_backup")
    if target.exists():
        raise SourceHealthBackupError("restore_destination_exists_refusing_overwrite")
    verified = verify_source_health_backup(source)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(
        prefix=f".{target.name}.", suffix=".restore", dir=target.parent
    )
    os.close(fd)
    temp = Path(temp_name)
    try:
        with source.open("rb") as src, temp.open("wb") as dst:
            while chunk := src.read(1024 * 1024):
                dst.write(chunk)
            dst.flush()
            os.fsync(dst.fileno())
        restored = _validate_snapshot(temp)
        if (restored.event_count, restored.head_hash) != (
            verified.event_count, verified.head_hash
        ):
            raise SourceHealthBackupError("restored_snapshot_does_not_match_verified_backup")
        _publish_without_overwrite(temp, target)
        return SourceHealthBackupReport(
            str(target), restored.event_count, restored.head_hash, True
        )
    except Exception:
        temp.unlink(missing_ok=True)
        raise
