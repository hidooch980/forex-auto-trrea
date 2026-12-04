from __future__ import annotations

import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from dataclasses import replace
from pathlib import Path

from mgx.gfimac import CostClass, SourceContract, SourceStatus
from mgx.local_store import MGXLocalStore
from mgx.source_health import ObservationOutcome


def reviewed_source():
    return SourceContract(
        source_id="feed-a", provider_name="Reviewed Fixture",
        source_type="market_data", official_url="https://example.test/data",
        data_categories=("spot_quote",), terms_reference="https://example.test/terms",
        cost_class=CostClass.FREE, rate_limit_reference="published quota",
        coverage=("EURUSD",), auth_method="none", update_cadence_seconds=60,
        status=SourceStatus.REVIEWED, reviewed_at_utc="2026-12-05T00:00:00Z",
    )


class MGXLocalStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.store = MGXLocalStore(self.root / "mgx.sqlite3")

    def tearDown(self):
        self.temp.cleanup()

    def populate(self):
        self.store.sources.register(
            reviewed_source(), event_id="source-register", actor_ref="test",
            recorded_at_utc="2026-12-05T00:00:00Z",
            idempotency_key="source-register-idem",
        )
        self.store.sources.observe(
            source_id="feed-a", outcome=ObservationOutcome.SUCCESS,
            observed_at_utc="2026-12-05T00:00:01Z", latency_ms=80,
            event_id="source-health", actor_ref="test",
            recorded_at_utc="2026-12-05T00:00:02Z",
            idempotency_key="source-health-idem",
        )
        self.store.journal.append(
            event_id="research-event", event_type="research_artifact",
            subject_id="EURUSD:H1", actor_ref="test",
            recorded_at_utc="2026-12-05T00:00:03Z",
            idempotency_key="research-idem",
            payload={"source_ids": ["feed-a"], "disposition": "HUMAN_REVIEW_ONLY"},
        )

    def test_one_backup_restores_both_ledgers_and_health_observations(self):
        self.populate()
        before = self.store.verify()
        self.assertTrue(before.valid)
        self.assertNotEqual(Path(self.store.journal.path).resolve(), Path(self.store.sources.path).resolve())
        backup = self.root / "backups" / "mgx.sqlite3"
        report = self.store.create_backup(backup)
        self.assertEqual(report.event_count, 1)
        self.assertEqual(report.source_event_count, 2)
        self.assertTrue(report.chain_valid)
        self.assertTrue(report.source_chain_valid)

        restored, restored_report = MGXLocalStore.restore_to_new_path(
            backup, self.root / "recovery" / "restored.sqlite3",
        )
        after = restored.verify()
        self.assertTrue(after.valid)
        self.assertEqual(after.phase3_event_count, 1)
        self.assertEqual(after.source_event_count, 2)
        self.assertEqual(restored.sources.get("feed-a")[0], 1)
        self.assertEqual(
            restored.sources.health("feed-a", as_of_utc="2026-12-05T00:00:05Z").state,
            "RECENT_SUCCESS_REPORTED",
        )
        self.assertEqual(restored_report.source_head_hash, report.source_head_hash)

    def test_backup_verification_rejects_tampered_source_registry(self):
        self.populate()
        backup = self.root / "backup.sqlite3"
        self.store.create_backup(backup)
        conn = sqlite3.connect(backup / "source_registry.sqlite3")
        try:
            conn.execute("DROP TRIGGER source_events_no_update")
            conn.execute("UPDATE source_events SET payload_json='{}' WHERE sequence=1")
            conn.commit()
        finally:
            conn.close()
        with self.assertRaisesRegex(ValueError, "missing_append_only_triggers"):
            MGXLocalStore.verify_backup(backup)

    def test_backup_verification_rejects_source_hash_chain_tampering(self):
        self.populate()
        backup = self.root / "chain-tampered-backup"
        self.store.create_backup(backup)
        conn = sqlite3.connect(backup / "source_registry.sqlite3")
        try:
            conn.execute("DROP TRIGGER source_events_no_update")
            conn.execute("UPDATE source_events SET payload_json='{}' WHERE sequence=1")
            conn.execute("""
                CREATE TRIGGER source_events_no_update
                BEFORE UPDATE ON source_events
                BEGIN SELECT RAISE(ABORT, 'source event log is append-only'); END
            """)
            conn.commit()
        finally:
            conn.close()
        with self.assertRaisesRegex(ValueError, "source_registry_backup_chain_invalid"):
            MGXLocalStore.verify_backup(backup)

    def test_strict_gfimac_entry_point_always_enforces_source_health(self):
        with patch("mgx.gfimac.fuse_evidence", return_value="fused") as fuse:
            result = self.store.fuse_gfimac_evidence(
                (), policies={}, as_of_utc="2026-12-05T00:00:00Z",
            )
        self.assertEqual(result, "fused")
        self.assertIs(fuse.call_args.kwargs["require_source_health"], True)
        self.assertEqual(fuse.call_args.kwargs["source_health_by_id"], {})
        self.assertIsNotNone(fuse.call_args.kwargs["source_registry"])

    def test_strict_mieds_entry_point_always_enforces_source_health(self):
        with patch("mgx.mieds.scan_opportunities", return_value="scanned") as scan:
            result = self.store.scan_mieds_opportunities(
                (), now_utc="2026-12-05T00:00:00Z", trigger_confirmations={},
            )
        self.assertEqual(result, "scanned")
        self.assertEqual(scan.call_args.kwargs["source_health_state_by_id"], {})

    def test_strict_entry_points_reject_health_gate_override(self):
        with self.assertRaisesRegex(ValueError, "managed_by_local_store"):
            self.store.fuse_gfimac_evidence(
                (), policies={}, as_of_utc="2026-12-05T00:00:00Z",
                require_source_health=False,
            )
        with self.assertRaisesRegex(ValueError, "managed_by_local_store"):
            self.store.scan_mieds_opportunities(
                (), now_utc="2026-12-05T00:00:00Z", trigger_confirmations={},
                source_health_state_by_id={},
            )

    def test_backup_of_phase3_only_database_remains_supported(self):
        from mgx.phase3_runtime import Phase3Journal
        journal = Phase3Journal(self.root / "phase3-only.sqlite3")
        journal.append(
            event_id="event", event_type="research_artifact", subject_id="x",
            actor_ref="test", recorded_at_utc="2026-12-05T00:00:00Z",
            idempotency_key="idem", payload={"ok": True},
        )
        from mgx.phase3_backup import create_verified_backup
        report = create_verified_backup(journal, self.root / "phase3-only-backup.sqlite3")
        self.assertEqual(report.source_event_count, 0)
        self.assertIsNone(report.source_chain_valid)


if __name__ == "__main__":
    unittest.main()
