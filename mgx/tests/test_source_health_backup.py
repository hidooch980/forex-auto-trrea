from __future__ import annotations

import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from dataclasses import replace

from mgx.gfimac import CostClass, SourceContract, SourceStatus
from mgx.source_health import ObservationOutcome, PersistentSourceRegistry
from mgx.source_health_backup import (
    SourceHealthBackupError,
    create_verified_source_health_backup,
    restore_verified_source_health_backup,
    verify_source_health_backup,
)


def source():
    return SourceContract(
        source_id="feed-a", provider_name="Example Data",
        source_type="market_data", official_url="https://example.test/data",
        data_categories=("spot_quote",), terms_reference="https://example.test/terms",
        cost_class=CostClass.FREE, rate_limit_reference="published quota",
        coverage=("EURUSD",), auth_method="none", update_cadence_seconds=60,
        status=SourceStatus.REVIEWED, reviewed_at_utc="2026-12-05T00:00:00Z",
    )


class SourceHealthBackupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.live = self.root / "source-health.sqlite3"
        self.registry = PersistentSourceRegistry.create_new(self.live)
        self.registry.register(
            source(), event_id="register-a", actor_ref="test",
            recorded_at_utc="2026-12-05T00:00:01Z", idempotency_key="register-a",
        )
        self.registry.observe(
            source_id="feed-a", outcome=ObservationOutcome.SUCCESS,
            observed_at_utc="2026-12-05T00:00:02Z", latency_ms=45,
            event_id="health-a", actor_ref="test",
            recorded_at_utc="2026-12-05T00:00:03Z", idempotency_key="health-a",
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_backup_verify_restore_preserves_registry_and_health(self):
        backup = self.root / "backup" / "sources.sqlite3"
        report = create_verified_source_health_backup(self.registry, backup)
        self.assertTrue(report.chain_valid)
        self.assertEqual(report.event_count, 2)
        verified = verify_source_health_backup(backup)
        self.assertEqual(verified.head_hash, report.head_hash)

        restored_path = self.root / "restore" / "sources.sqlite3"
        restored_report = restore_verified_source_health_backup(backup, restored_path)
        restored = PersistentSourceRegistry(restored_path)
        self.assertTrue(restored.verify())
        self.assertEqual(restored.history("feed-a"), self.registry.history("feed-a"))
        self.assertEqual(restored.observation_history("feed-a"), self.registry.observation_history("feed-a"))
        self.assertEqual(restored_report.head_hash, report.head_hash)

    def test_backup_and_restore_never_overwrite_existing_files(self):
        backup = self.root / "backup.sqlite3"
        create_verified_source_health_backup(self.registry, backup)
        with self.assertRaisesRegex(SourceHealthBackupError, "exists_refusing_overwrite"):
            create_verified_source_health_backup(self.registry, backup)
        target = self.root / "existing.sqlite3"
        target.write_bytes(b"keep-me")
        with self.assertRaisesRegex(SourceHealthBackupError, "exists_refusing_overwrite"):
            restore_verified_source_health_backup(backup, target)
        self.assertEqual(target.read_bytes(), b"keep-me")

    def test_backup_destination_cannot_be_live_registry(self):
        with self.assertRaisesRegex(SourceHealthBackupError, "differ_from_live"):
            create_verified_source_health_backup(self.registry, self.live)

    def test_missing_append_only_trigger_is_rejected(self):
        backup = self.root / "backup.sqlite3"
        create_verified_source_health_backup(self.registry, backup)
        conn = sqlite3.connect(backup)
        try:
            conn.execute("DROP TRIGGER source_events_no_delete")
            conn.commit()
        finally:
            conn.close()
        with self.assertRaisesRegex(SourceHealthBackupError, "missing_append_only"):
            verify_source_health_backup(backup)

    def test_tampered_backup_is_rejected(self):
        backup = self.root / "backup.sqlite3"
        create_verified_source_health_backup(self.registry, backup)
        tampered = self.root / "tampered.sqlite3"
        shutil.copyfile(backup, tampered)
        conn = sqlite3.connect(tampered)
        try:
            conn.execute("DROP TRIGGER source_events_no_update")
            conn.execute("UPDATE source_events SET payload_json='{}' WHERE sequence=1")
            conn.commit()
        finally:
            conn.close()
        with self.assertRaises(SourceHealthBackupError):
            verify_source_health_backup(tampered)

    def test_restore_refuses_tampered_backup_without_creating_target(self):
        backup = self.root / "backup.sqlite3"
        create_verified_source_health_backup(self.registry, backup)
        conn = sqlite3.connect(backup)
        try:
            conn.execute("DROP TRIGGER source_events_no_update")
            conn.execute("UPDATE source_events SET payload_json='{}' WHERE sequence=1")
            conn.commit()
        finally:
            conn.close()
        target = self.root / "restored.sqlite3"
        with self.assertRaises(SourceHealthBackupError):
            restore_verified_source_health_backup(backup, target)
        self.assertFalse(target.exists())


if __name__ == "__main__":
    unittest.main()
