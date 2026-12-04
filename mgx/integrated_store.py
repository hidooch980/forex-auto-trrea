"""Single-file local composition for Phase 3 and persistent source-health journals.

Both append-only journals share one SQLite database file and can therefore be
snapshotted and restored as one consistent backup set. This remains offline
storage, not authenticated identity or production-grade external immutability.
"""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile

from mgx.phase3_runtime import Phase3Journal, Phase3StoreError
from mgx.source_health import PersistentSourceRegistry, SourceHealthError


class IntegratedStoreError(ValueError):
    """Invalid integrated journal or backup state."""


@dataclass(frozen=True)
class IntegratedBackupReport:
    path: str
    phase3_event_count: int
    phase3_head_hash: str
    source_event_count: int
    source_head_hash: str
    both_chains_valid: bool


class MGXIntegratedStore:
    """Place Phase 3 and source-health append-only journals in one SQLite file."""

    def __init__(self, path: str | Path):
        self.path = str(path)
        if self.path == ":memory:":
            raise IntegratedStoreError("file_backed_integrated_store_required")
        self.phase3 = Phase3Journal(path)
        self.sources = PersistentSourceRegistry(path)
        if not self.verify():
            raise IntegratedStoreError("integrated_journal_integrity_failed")

    def verify(self) -> bool:
        return self.phase3.verify() and self.sources.verify()

    def gfimac_snapshot(self, *, as_of_utc: str):
        """Return source contracts and health states from one verified point-in-time snapshot."""
        return self.sources.gfimac_snapshot(as_of_utc=as_of_utc)

    def fuse_evidence(self, records, *, as_of_utc: str, **options):
        """Run GFIMAC fusion with the registry and health map from one snapshot.

        Snapshot inputs are owned by this store and cannot be overridden by
        caller-supplied registries or health maps.
        """
        forbidden = {"source_registry", "source_health_by_id", "require_source_health"}
        if forbidden.intersection(options):
            raise IntegratedStoreError("gfimac_snapshot_inputs_are_store_managed")
        from mgx.gfimac import fuse_evidence

        registry, health = self.gfimac_snapshot(as_of_utc=as_of_utc)
        return fuse_evidence(
            records, as_of_utc=as_of_utc, source_registry=registry,
            source_health_by_id=health, require_source_health=True, **options,
        )

    def scan_opportunities(self, opportunities, *, now_utc: str, **options):
        """Run MIEDS with the source-health map from one verified point-in-time snapshot."""
        forbidden = {"source_health_state_by_id", "require_source_health"}
        if forbidden.intersection(options):
            raise IntegratedStoreError("mieds_source_health_inputs_are_store_managed")
        from mgx.mieds import scan_opportunities

        _, health = self.gfimac_snapshot(as_of_utc=now_utc)
        return scan_opportunities(
            opportunities, now_utc=now_utc, source_health_state_by_id=health,
            require_source_health=True, **options,
        )


def _report(path: Path) -> IntegratedBackupReport:
    if not path.is_file():
        raise IntegratedStoreError("integrated_backup_file_missing")
    try:
        with sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True) as conn:
            if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise IntegratedStoreError("sqlite_integrity_check_failed")
            tables = {
                row[0] for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            triggers = {
                row[0] for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='trigger'"
                ).fetchall()
            }
        required_tables = {"mgx_events", "source_events"}
        required_triggers = {
            "mgx_events_no_update", "mgx_events_no_delete",
            "source_events_no_update", "source_events_no_delete",
        }
        if not required_tables.issubset(tables):
            raise IntegratedStoreError("integrated_backup_missing_journal_table")
        if not required_triggers.issubset(triggers):
            raise IntegratedStoreError("integrated_backup_missing_append_only_trigger")
        store = MGXIntegratedStore(path)
        if not store.verify():
            raise IntegratedStoreError("integrated_backup_hash_chain_invalid")
        return IntegratedBackupReport(
            str(path), store.phase3.count, store.phase3.head_hash,
            store.sources.event_count, store.sources.head_hash, True,
        )
    except IntegratedStoreError:
        raise
    except (sqlite3.Error, Phase3StoreError, SourceHealthError, OSError, ValueError) as exc:
        raise IntegratedStoreError("integrated_backup_unreadable_or_invalid") from exc


def _publish_no_overwrite(temp: Path, target: Path) -> None:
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


def create_verified_integrated_backup(
    store: MGXIntegratedStore, destination: str | Path
) -> IntegratedBackupReport:
    """Take one consistent SQLite snapshot containing both complete journals."""
    if not isinstance(store, MGXIntegratedStore):
        raise TypeError("store_must_be_MGXIntegratedStore")
    source = Path(store.path).expanduser().resolve()
    target = Path(destination).expanduser().resolve()
    if source == target:
        raise IntegratedStoreError("backup_destination_must_differ_from_live_store")
    if target.exists():
        raise IntegratedStoreError("backup_destination_exists_refusing_overwrite")
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=target.parent)
    os.close(fd)
    temp = Path(temp_name)
    try:
        source_conn = sqlite3.connect(store.path, timeout=10.0)
        backup_conn = sqlite3.connect(temp)
        try:
            source_conn.backup(backup_conn)
        finally:
            backup_conn.close()
            source_conn.close()
        with temp.open("rb") as stream:
            os.fsync(stream.fileno())
        report = _report(temp)
        _publish_no_overwrite(temp, target)
        return IntegratedBackupReport(
            str(target), report.phase3_event_count, report.phase3_head_hash,
            report.source_event_count, report.source_head_hash, True,
        )
    except Exception:
        temp.unlink(missing_ok=True)
        raise


def verify_integrated_backup(path: str | Path) -> IntegratedBackupReport:
    """Verify SQLite integrity and both append-only hash chains."""
    return _report(Path(path).expanduser().resolve())


def restore_verified_integrated_backup(
    backup_path: str | Path, destination: str | Path
) -> IntegratedBackupReport:
    """Restore both journals to a new file; existing files are never overwritten."""
    source = Path(backup_path).expanduser().resolve()
    target = Path(destination).expanduser().resolve()
    if source == target:
        raise IntegratedStoreError("restore_destination_must_differ_from_backup")
    if target.exists():
        raise IntegratedStoreError("restore_destination_exists_refusing_overwrite")
    verified = verify_integrated_backup(source)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".restore", dir=target.parent)
    os.close(fd)
    temp = Path(temp_name)
    try:
        with source.open("rb") as src, temp.open("wb") as dst:
            shutil.copyfileobj(src, dst, length=1024 * 1024)
            dst.flush()
            os.fsync(dst.fileno())
        restored = _report(temp)
        expected = (
            verified.phase3_event_count, verified.phase3_head_hash,
            verified.source_event_count, verified.source_head_hash,
        )
        actual = (
            restored.phase3_event_count, restored.phase3_head_hash,
            restored.source_event_count, restored.source_head_hash,
        )
        if actual != expected:
            raise IntegratedStoreError("restored_journals_do_not_match_verified_backup")
        _publish_no_overwrite(temp, target)
        return IntegratedBackupReport(
            str(target), restored.phase3_event_count, restored.phase3_head_hash,
            restored.source_event_count, restored.source_head_hash, True,
        )
    except Exception:
        temp.unlink(missing_ok=True)
        raise
