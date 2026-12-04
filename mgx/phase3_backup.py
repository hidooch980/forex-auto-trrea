"""Verified offline backup and non-destructive restore helpers for the MGX journal."""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile

from mgx.phase3_runtime import Phase3Journal, Phase3StoreError
from mgx.source_health import PersistentSourceRegistry, SourceHealthError


class Phase3BackupError(ValueError):
    """Raised when a journal backup cannot be safely created or restored."""


@dataclass(frozen=True)
class BackupReport:
    path: str
    event_count: int
    head_hash: str
    chain_valid: bool
    source_event_count: int = 0
    source_head_hash: str | None = None
    source_chain_valid: bool | None = None


def _source_registry_metadata(path: str | Path) -> tuple[int, str] | None:
    """Verify the optional co-resident source registry without creating its schema."""
    resolved = Path(path).expanduser().resolve()
    # A writable connection is used only for reading metadata so SQLite can
    # resolve WAL sidecars consistently on platforms that restrict read-only
    # WAL access without a pre-existing shared-memory file.
    with sqlite3.connect(resolved) as conn:
        exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='source_events'"
        ).fetchone()
        if not exists:
            return None
        triggers = {
            row[0] for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='trigger'"
            ).fetchall()
        }
        if not {"source_events_no_update", "source_events_no_delete"}.issubset(triggers):
            raise Phase3BackupError("source registry is missing append-only triggers")
        count = int(conn.execute("SELECT COUNT(*) FROM source_events").fetchone()[0])
        row = conn.execute(
            "SELECT event_hash FROM source_events ORDER BY sequence DESC LIMIT 1"
        ).fetchone()
        head = row[0] if row else "0" * 64
    registry = PersistentSourceRegistry(path)
    if not registry.verify():
        raise Phase3BackupError("source registry hash chain verification failed")
    return count, head


def _validate_snapshot(path: Path) -> BackupReport:
    if not path.is_file():
        raise Phase3BackupError("backup file does not exist")
    try:
        with sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True) as conn:
            integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
            if integrity != "ok":
                raise Phase3BackupError("SQLite integrity check failed")
            triggers = {
                row[0] for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='trigger'"
                ).fetchall()
            }
            if not {"mgx_events_no_update", "mgx_events_no_delete"}.issubset(triggers):
                raise Phase3BackupError("backup is missing append-only journal triggers")
            count = int(conn.execute("SELECT COUNT(*) FROM mgx_events").fetchone()[0])
            row = conn.execute(
                "SELECT event_hash FROM mgx_events ORDER BY sequence DESC LIMIT 1"
            ).fetchone()
            head = row[0] if row else "0" * 64
        journal = Phase3Journal(path)
        if not journal.verify():
            raise Phase3BackupError("backup hash chain verification failed")
        if journal.count != count or journal.head_hash != head:
            raise Phase3BackupError("backup metadata changed during verification")
        source_meta = _source_registry_metadata(path)
        checkpoint_conn = journal._connect()
        try:
            checkpoint_conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            checkpoint_conn.close()
        return BackupReport(
            str(path), count, head, True,
            source_meta[0] if source_meta else 0,
            source_meta[1] if source_meta else None,
            True if source_meta else None,
        )
    except Phase3BackupError:
        raise
    except (sqlite3.Error, Phase3StoreError, OSError, ValueError) as exc:
        raise Phase3BackupError("backup is unreadable or invalid") from exc


def create_verified_backup(
    journal: Phase3Journal, destination: str | Path, *,
    source_registry: PersistentSourceRegistry | None = None,
) -> BackupReport:
    """Create a consistent SQLite snapshot; refuse to overwrite an existing backup."""
    if not isinstance(journal, Phase3Journal):
        raise TypeError("journal must be a Phase3Journal")
    source = Path(journal.path).expanduser().resolve()
    if source_registry is not None and Path(source_registry.path).expanduser().resolve() != source:
        raise Phase3BackupError("source_registry_must_share_the_phase3_database_file")
    target = Path(destination).expanduser().resolve()
    if source == target:
        raise Phase3BackupError("backup destination must differ from the live journal")
    if target.exists():
        raise Phase3BackupError("backup destination already exists; refusing overwrite")
    if not source.is_file():
        raise Phase3BackupError("live journal file does not exist")
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=target.parent)
    os.close(fd)
    temp = Path(temp_name)
    try:
        # Use a fresh database connection so the snapshot includes every
        # co-resident ledger, not merely tables observed by a long-lived
        # journal connection.
        source_conn = (
            source_registry._connect() if source_registry is not None
            else sqlite3.connect(source, timeout=journal.timeout_seconds)
        )
        source_conn.execute(f"PRAGMA busy_timeout={int(journal.timeout_seconds * 1000)}")
        backup_conn = sqlite3.connect(temp)
        try:
            source_conn.backup(backup_conn)
        finally:
            backup_conn.close()
            source_conn.close()
        with temp.open("rb") as stream:
            os.fsync(stream.fileno())
        report = _validate_snapshot(temp)
        if report.event_count != journal.count or report.head_hash != journal.head_hash:
            raise Phase3BackupError("backup snapshot does not match the live journal head")
        live_source_meta = (
            _source_registry_metadata(source_registry.path)
            if source_registry is not None else _source_registry_metadata(source)
        )
        if (report.source_event_count, report.source_head_hash) != (
            live_source_meta if live_source_meta else (0, None)
        ):
            raise Phase3BackupError("backup snapshot does not match the live source registry head")
        os.replace(temp, target)
        try:
            directory_fd = os.open(target.parent, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        except OSError:
            pass
        return BackupReport(str(target), report.event_count, report.head_hash, True)
    except Exception:
        try:
            temp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def verify_backup(path: str | Path) -> BackupReport:
    """Verify SQLite integrity, append-only triggers and the complete event chain."""
    return _validate_snapshot(Path(path).expanduser().resolve())


def restore_verified_backup(backup_path: str | Path, destination: str | Path) -> BackupReport:
    """Restore to a new file only; never overwrite an existing journal."""
    source = Path(backup_path).expanduser().resolve()
    target = Path(destination).expanduser().resolve()
    if source == target:
        raise Phase3BackupError("restore destination must differ from backup")
    if target.exists():
        raise Phase3BackupError("restore destination already exists; refusing overwrite")
    verified = verify_backup(source)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".restore", dir=target.parent)
    os.close(fd)
    temp = Path(temp_name)
    try:
        shutil.copyfile(source, temp)
        with temp.open("rb") as stream:
            os.fsync(stream.fileno())
        restored = _validate_snapshot(temp)
        if (restored.event_count, restored.head_hash) != (verified.event_count, verified.head_hash):
            raise Phase3BackupError("restored journal does not match verified backup")
        if (restored.source_event_count, restored.source_head_hash) != (
            verified.source_event_count, verified.source_head_hash
        ):
            raise Phase3BackupError("restored source registry does not match verified backup")
        os.replace(temp, target)
        return BackupReport(str(target), restored.event_count, restored.head_hash, True)
    except Exception:
        try:
            temp.unlink(missing_ok=True)
        except OSError:
            pass
        raise
