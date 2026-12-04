"""Single-file local MGX persistence boundary for Phase 3 and source intelligence.

Both append-only ledgers share one SQLite database file so one SQLite online
backup captures a consistent snapshot of research events, source revisions,
and health observations. This remains a local/offline storage component.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from mgx.phase3_backup import (
    BackupReport, create_verified_backup, restore_verified_backup, verify_backup,
)
from mgx.phase3_runtime import Phase3Journal
from mgx.source_health import PersistentSourceRegistry


@dataclass(frozen=True)
class LocalStoreIntegrity:
    phase3_valid: bool
    source_registry_valid: bool
    phase3_event_count: int
    source_event_count: int

    @property
    def valid(self) -> bool:
        return self.phase3_valid and self.source_registry_valid


class MGXLocalStore:
    """Coordinates two independently chained ledgers in one SQLite file."""

    def __init__(self, path: str | Path):
        self.path = str(path)
        self.journal = Phase3Journal(path)
        self.sources = PersistentSourceRegistry(path)

    def verify(self) -> LocalStoreIntegrity:
        phase3_valid = self.journal.verify()
        source_valid = self.sources.verify()
        return LocalStoreIntegrity(
            phase3_valid=phase3_valid,
            source_registry_valid=source_valid,
            phase3_event_count=self.journal.count,
            source_event_count=self._source_event_count(),
        )

    def _source_event_count(self) -> int:
        import sqlite3
        from contextlib import closing

        with closing(self.sources._connect()) as conn:
            return int(conn.execute("SELECT COUNT(*) FROM source_events").fetchone()[0])

    def create_backup(self, destination: str | Path) -> BackupReport:
        integrity = self.verify()
        if not integrity.valid:
            raise ValueError("local_store_integrity_failed_backup_refused")
        report = create_verified_backup(self.journal, destination)
        if report.source_chain_valid is not True:
            raise ValueError("backup_did_not_verify_source_registry")
        if report.source_event_count != integrity.source_event_count:
            raise ValueError("backup_source_event_count_mismatch")
        return report

    @classmethod
    def verify_backup(cls, backup_path: str | Path) -> BackupReport:
        return verify_backup(backup_path)

    @classmethod
    def restore_to_new_path(
        cls, backup_path: str | Path, destination: str | Path,
    ) -> tuple["MGXLocalStore", BackupReport]:
        report = restore_verified_backup(backup_path, destination)
        restored = cls(destination)
        integrity = restored.verify()
        if not integrity.valid:
            raise ValueError("restored_local_store_integrity_failed")
        if integrity.source_event_count != report.source_event_count:
            raise ValueError("restored_source_event_count_mismatch")
        return restored, report
