"""Coordinated offline MGX stores with a verified multi-database backup bundle.

Phase 3 and Source Registry retain independent SQLite databases and hash chains.
A backup bundle captures and verifies both files; this is not a distributed
transaction or remote replication system.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile

from mgx.phase3_backup import (
    BackupReport, create_verified_backup, verify_backup as verify_phase3_backup,
)
from mgx.phase3_runtime import Phase3Journal, StoredEvent
from mgx.source_health import PersistentSourceRegistry


@dataclass(frozen=True)
class ProviderIngestResult:
    validation: object
    persisted: bool
    event: StoredEvent | None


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
    """Composition root for separate Phase 3 and source-registry SQLite files."""

    MANIFEST_VERSION = "MGX_LOCAL_BACKUP_V1"

    def __init__(self, path: str | Path):
        resolved = Path(path).expanduser().resolve()
        self.path = str(resolved)
        self.source_path = str(resolved.with_name(resolved.name + ".sources.sqlite3"))
        self.journal = Phase3Journal(resolved)
        self.sources = PersistentSourceRegistry(self.source_path)

    def verify(self) -> LocalStoreIntegrity:
        return LocalStoreIntegrity(
            phase3_valid=self.journal.verify(),
            source_registry_valid=self.sources.verify(),
            phase3_event_count=self.journal.count,
            source_event_count=self.sources.event_count,
        )

    def _create_source_snapshot(self, destination: Path) -> tuple[int, str]:
        source_conn = self.sources._connect()
        backup_conn = sqlite3.connect(destination)
        try:
            source_conn.backup(backup_conn)
        finally:
            backup_conn.close()
            source_conn.close()
        with sqlite3.connect(destination) as conn:
            integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
            triggers = {row[0] for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='trigger'"
            )}
        if integrity != "ok":
            raise ValueError("source_registry_backup_sqlite_integrity_failed")
        if not {"source_events_no_update", "source_events_no_delete"}.issubset(triggers):
            raise ValueError("source_registry_backup_missing_append_only_triggers")
        snapshot = PersistentSourceRegistry(destination)
        if not snapshot.verify():
            raise ValueError("source_registry_backup_chain_invalid")
        with Path(destination).open("rb") as stream:
            os.fsync(stream.fileno())
        return snapshot.event_count, snapshot.head_hash

    @classmethod
    def _verify_bundle(cls, backup_path: str | Path) -> BackupReport:
        root = Path(backup_path).expanduser().resolve()
        if not root.is_dir():
            raise ValueError("mgx_backup_bundle_directory_required")
        manifest_path = root / "manifest.json"
        phase3_path = root / "phase3.sqlite3"
        source_path = root / "source_registry.sqlite3"
        if not all(path.is_file() for path in (manifest_path, phase3_path, source_path)):
            raise ValueError("mgx_backup_bundle_incomplete")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("format") != cls.MANIFEST_VERSION:
            raise ValueError("mgx_backup_bundle_version_unsupported")

        phase3 = verify_phase3_backup(phase3_path)
        with sqlite3.connect(source_path) as conn:
            integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
            triggers = {row[0] for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='trigger'"
            )}
        if integrity != "ok":
            raise ValueError("source_registry_backup_sqlite_integrity_failed")
        if not {"source_events_no_update", "source_events_no_delete"}.issubset(triggers):
            raise ValueError("source_registry_backup_missing_append_only_triggers")
        source = PersistentSourceRegistry(source_path)
        if not source.verify():
            raise ValueError("source_registry_backup_chain_invalid")

        expected = manifest.get("ledgers", {})
        if expected.get("phase3") != {
            "event_count": phase3.event_count, "head_hash": phase3.head_hash,
        }:
            raise ValueError("phase3_backup_manifest_mismatch")
        if expected.get("source_registry") != {
            "event_count": source.event_count, "head_hash": source.head_hash,
        }:
            raise ValueError("source_registry_backup_manifest_mismatch")
        return BackupReport(
            str(root), phase3.event_count, phase3.head_hash, True,
            source.event_count, source.head_hash, True,
        )

    def create_backup(self, destination: str | Path) -> BackupReport:
        integrity = self.verify()
        if not integrity.valid:
            raise ValueError("local_store_integrity_failed_backup_refused")
        target = Path(destination).expanduser().resolve()
        if target.exists():
            raise FileExistsError("backup destination exists; refusing overwrite")
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = Path(tempfile.mkdtemp(prefix=f".{target.name}.", dir=target.parent))
        try:
            phase3 = create_verified_backup(self.journal, temp / "phase3.sqlite3")
            source_count, source_head = self._create_source_snapshot(
                temp / "source_registry.sqlite3",
            )
            if (source_count, source_head) != (
                integrity.source_event_count, self.sources.head_hash,
            ):
                raise ValueError("source_registry_backup_snapshot_mismatch")
            manifest = {
                "format": self.MANIFEST_VERSION,
                "ledgers": {
                    "phase3": {
                        "event_count": phase3.event_count,
                        "head_hash": phase3.head_hash,
                    },
                    "source_registry": {
                        "event_count": source_count,
                        "head_hash": source_head,
                    },
                },
                "limitations": [
                    "local_offline_backup_bundle",
                    "independent_hash_chains",
                    "no_cross_ledger_atomic_transaction",
                    "no_external_immutable_checkpoint",
                ],
            }
            (temp / "manifest.json").write_text(
                json.dumps(manifest, sort_keys=True, indent=2) + "\n",
                encoding="utf-8",
            )
            report = self._verify_bundle(temp)
            os.replace(temp, target)
            return BackupReport(
                str(target), report.event_count, report.head_hash, True,
                report.source_event_count, report.source_head_hash, True,
            )
        except Exception:
            shutil.rmtree(temp, ignore_errors=True)
            raise

    def validate_provider_batch(self, batch, *, request):
        """Validate a batch against the exact latest persistent source revision."""
        from mgx.provider_adapter import (
            ProviderAdapterError, ProviderBatch, validate_provider_batch,
        )

        if not isinstance(batch, ProviderBatch):
            raise ProviderAdapterError("provider_batch_type_required")
        if not isinstance(batch.source_id, str) or not batch.source_id.strip():
            raise ProviderAdapterError("batch_source_id_required")
        revision, source = self.sources.get(batch.source_id)
        return validate_provider_batch(
            batch, request=request, source=source,
            expected_source_revision=revision,
        )

    @staticmethod
    def _parse_utc(value: str, field: str) -> datetime:
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{field}_required")
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError(f"{field}_invalid") from exc
        if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
            raise ValueError(f"{field}_must_be_utc")
        return parsed.astimezone(timezone.utc)

    def ingest_provider_batch(
        self, batch, *, request, actor_ref: str, recorded_at_utc: str,
    ) -> ProviderIngestResult:
        """Validate and append a complete provider batch to the Phase 3 journal.

        This does not mark the source healthy or update the source registry.
        The source catalogue and research journal are separate databases, so
        the caller must treat their operations as independently committed.
        """
        validation = self.validate_provider_batch(batch, request=request)
        if not validation.promotion_eligible:
            return ProviderIngestResult(validation, False, None)
        recorded = self._parse_utc(recorded_at_utc, "recorded_at_utc")
        received = self._parse_utc(batch.received_at_utc, "batch_received_at_utc")
        if recorded < received:
            raise ValueError("journal_record_time_before_provider_batch_receive")

        records = []
        for record in batch.records:
            item = asdict(record)
            item["quality_status"] = record.quality_status.value
            records.append(item)
        payload = {
            "schema_version": "MGX_PROVIDER_BATCH_V1",
            "request": asdict(request),
            "source_id": batch.source_id,
            "source_revision": batch.source_revision,
            "adapter_id": batch.adapter_id,
            "adapter_version": batch.adapter_version,
            "source_version": batch.source_version,
            "rights_basis": batch.rights_basis,
            "received_at_utc": batch.received_at_utc,
            "complete": batch.complete,
            "records": records,
            "validation": {
                "disposition": validation.disposition,
                "accepted_record_ids": list(validation.accepted_record_ids),
                "promotion_eligible": validation.promotion_eligible,
            },
        }
        request_identity = {
            "payload": payload, "actor_ref": actor_ref,
            "recorded_at_utc": recorded.isoformat().replace("+00:00", "Z"),
        }
        digest = hashlib.sha256(
            json.dumps(request_identity, sort_keys=True, separators=(",", ":"),
                       ensure_ascii=False, allow_nan=False).encode("utf-8")
        ).hexdigest()
        event = self.journal.append(
            event_id=f"provider-batch:{digest[:48]}",
            event_type="market_data_batch",
            subject_id=request.request_id,
            actor_ref=actor_ref,
            recorded_at_utc=recorded.isoformat().replace("+00:00", "Z"),
            idempotency_key=f"provider-batch:{digest}",
            payload=payload,
        )
        return ProviderIngestResult(validation, True, event)

    def list_provider_batches(
        self, *, after_sequence: int = 0, limit: int = 100,
    ) -> tuple[StoredEvent, ...]:
        """Return persisted provider batches from the verified Phase 3 journal."""
        if not self.journal.verify():
            raise ValueError("phase3_journal_integrity_failed")
        return tuple(
            event for event in self.journal.list_events(
                after_sequence=after_sequence, limit=limit,
            )
            if event.event_type == "market_data_batch"
        )

    def load_provider_records(
        self, *, after_sequence: int = 0, page_size: int = 500,
    ):
        """Replay current-revision provider records across all journal pages."""
        from mgx.gfimac import DataRecord, DataStatus

        if not self.journal.verify():
            raise ValueError("phase3_journal_integrity_failed")
        records = []
        current_revisions: dict[str, int] = {}
        cursor = after_sequence
        while True:
            page = self.journal.list_events(after_sequence=cursor, limit=page_size)
            if not page:
                break
            for event in page:
                cursor = event.sequence
                if event.event_type != "market_data_batch":
                    continue
                payload = event.payload
                source_id = payload.get("source_id")
                if not isinstance(source_id, str) or not source_id:
                    raise ValueError("persisted_provider_source_id_invalid")
                if source_id not in current_revisions:
                    try:
                        current_revisions[source_id] = self.sources.get(source_id)[0]
                    except (TypeError, ValueError):
                        current_revisions[source_id] = -1
                if payload.get("source_revision") != current_revisions[source_id]:
                    continue
                raw_records = payload.get("records")
                if not isinstance(raw_records, list):
                    raise ValueError("persisted_provider_records_malformed")
                for raw in raw_records:
                    if not isinstance(raw, dict):
                        raise ValueError("persisted_provider_record_malformed")
                    item = dict(raw)
                    try:
                        item["quality_status"] = DataStatus(item["quality_status"])
                        record = DataRecord(**item)
                        record.validate()
                    except (KeyError, TypeError, ValueError) as exc:
                        raise ValueError("persisted_provider_record_invalid") from exc
                    records.append(record)
        return tuple(records)

    def fuse_persisted_gfimac_evidence(
        self, *, policies, as_of_utc: str, after_sequence: int = 0,
        page_size: int = 500, **kwargs,
    ):
        """Replay provider records through strict GFIMAC source-health gates."""
        return self.fuse_gfimac_evidence(
            self.load_provider_records(
                after_sequence=after_sequence, page_size=page_size,
            ),
            policies=policies, as_of_utc=as_of_utc, **kwargs,
        )

    def fuse_gfimac_evidence(self, records, *, policies, as_of_utc: str, **kwargs):
        """Strict application path: GFIMAC evidence fusion always requires source health."""
        reserved = {"source_registry", "source_health_by_id", "require_source_health"}
        if reserved.intersection(kwargs):
            raise ValueError("source_health_gate_arguments_are_managed_by_local_store")
        from mgx.gfimac import fuse_evidence

        return fuse_evidence(
            records, policies=policies, as_of_utc=as_of_utc,
            source_registry=self.sources.to_gfimac_registry(),
            source_health_by_id=self.sources.health_status_map(as_of_utc=as_of_utc),
            require_source_health=True, **kwargs,
        )

    def scan_mieds_opportunities(
        self, opportunities, *, now_utc: str, trigger_confirmations, **kwargs,
    ):
        """Strict application path: MIEDS opportunity scanning always requires source health."""
        if "source_health_state_by_id" in kwargs:
            raise ValueError("source_health_gate_arguments_are_managed_by_local_store")
        from mgx.mieds import scan_opportunities

        return scan_opportunities(
            opportunities, now_utc=now_utc,
            trigger_confirmations=trigger_confirmations,
            source_health_state_by_id=self.sources.health_status_map(as_of_utc=now_utc),
            **kwargs,
        )

    @classmethod
    def verify_backup(cls, backup_path: str | Path) -> BackupReport:
        return cls._verify_bundle(backup_path)

    @classmethod
    def restore_to_new_path(
        cls, backup_path: str | Path, destination: str | Path,
    ) -> tuple["MGXLocalStore", BackupReport]:
        report = cls._verify_bundle(backup_path)
        root = Path(backup_path).expanduser().resolve()
        target = Path(destination).expanduser().resolve()
        source_target = Path(str(target) + ".sources.sqlite3")
        if target.exists() or source_target.exists():
            raise FileExistsError("restore destination exists; refusing overwrite")
        target.parent.mkdir(parents=True, exist_ok=True)
        temp_phase3 = target.with_name(f".{target.name}.restore")
        temp_source = source_target.with_name(f".{source_target.name}.restore")
        try:
            shutil.copyfile(root / "phase3.sqlite3", temp_phase3)
            shutil.copyfile(root / "source_registry.sqlite3", temp_source)
            os.replace(temp_phase3, target)
            os.replace(temp_source, source_target)
        except Exception:
            temp_phase3.unlink(missing_ok=True)
            temp_source.unlink(missing_ok=True)
            target.unlink(missing_ok=True)
            source_target.unlink(missing_ok=True)
            raise
        try:
            restored = cls(target)
            if not restored.verify().valid:
                raise ValueError("restored_local_store_integrity_failed")
            return restored, report
        except Exception:
            target.unlink(missing_ok=True)
            source_target.unlink(missing_ok=True)
            raise
