from __future__ import annotations

from dataclasses import replace
import tempfile
import unittest
from pathlib import Path

from mgx.cftc_bpr_import import import_bpr_table_text
from mgx.cftc_bpr_store import (
    BPRPersistenceError,
    load_persisted_cftc_bpr_import,
    persist_cftc_bpr_import,
)
from mgx.integrated_store import MGXIntegratedStore

NOW = "2026-12-08T12:00:00Z"
TABLE = """CBT TEST CONTRACT | U.S. | 4 | 100 | 10.0 | 50 | 5.0 | 1000
NON U.S. | 6 | 200 | 20.0 | 100 | 10.0 |
 | 10 | 300 | 30.0 | 150 | 15.0 |
"""


class CFTCBPRPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = MGXIntegratedStore.create_new(Path(self.temp.name) / "mgx.sqlite3")
        self.report = import_bpr_table_text(
            TABLE, report_date="2026-12-01", imported_at_utc=NOW,
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_persists_and_loads_monthly_aggregate_with_fail_closed_source(self):
        result = persist_cftc_bpr_import(self.store, self.report, actor_ref="local-operator")
        self.assertEqual(result.position_count, 2)
        self.assertEqual(result.source_status, "REGISTERED_UNVERIFIED")
        self.assertEqual(result.source_health_state, "SOURCE_UNREVIEWED")
        self.assertEqual(result.provenance_status, "UNVERIFIED_IMPORT")
        self.assertEqual(result.trade_signal, "NO_TRADE")
        self.assertFalse(result.execution_allowed)
        payload = load_persisted_cftc_bpr_import(self.store, raw_sha256=self.report.raw_sha256)
        self.assertEqual(payload["position_count"], 2)
        self.assertEqual(payload["report_frequency"], "MONTHLY")
        self.assertEqual(payload["position_scope"], "AGGREGATE_FUTURES_BANK_GROUPS")
        self.assertFalse(payload["publication_timestamp_verified"])
        self.assertFalse(payload["source_health_observation_created"])
        self.assertTrue(self.store.verify())
        self.assertTrue(self.store.sources.verify())

    def test_reimport_is_idempotent(self):
        first = persist_cftc_bpr_import(self.store, self.report, actor_ref="local-operator")
        before = self.store.phase3.count
        second = persist_cftc_bpr_import(self.store, self.report, actor_ref="local-operator")
        self.assertEqual(first.event_hash, second.event_hash)
        self.assertEqual(before, self.store.phase3.count)
        self.assertEqual(self.store.sources.event_count, 1)

    def test_rejects_unsafe_report_and_invalid_actor(self):
        with self.assertRaisesRegex(BPRPersistenceError, "unsafe_import_report_state"):
            persist_cftc_bpr_import(
                self.store, replace(self.report, execution_allowed=True),
                actor_ref="local-operator",
            )
        with self.assertRaisesRegex(BPRPersistenceError, "actor_ref_invalid"):
            persist_cftc_bpr_import(self.store, self.report, actor_ref=" ")

    def test_rejects_missing_or_invalid_import(self):
        with self.assertRaisesRegex(BPRPersistenceError, "cftc_bpr_import_not_found"):
            load_persisted_cftc_bpr_import(self.store, raw_sha256="a" * 64)
        with self.assertRaisesRegex(BPRPersistenceError, "raw_sha256_invalid"):
            load_persisted_cftc_bpr_import(self.store, raw_sha256="bad")


if __name__ == "__main__":
    unittest.main()
