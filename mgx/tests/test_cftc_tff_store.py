from __future__ import annotations

from dataclasses import replace
import tempfile
import unittest
from pathlib import Path

from mgx.cftc_tff_import import import_tff_futures_only_csv
from mgx.cftc_tff_store import (
    CFTCPersistenceError,
    load_persisted_cftc_tff_import,
    persist_cftc_tff_import,
)
from mgx.integrated_store import MGXIntegratedStore

HEADER = (
    "Market_and_Exchange_Names,Report_Date_as_YYYY_MM_DD,Open_Interest_All,"
    "Dealer_Positions_Long_All,Dealer_Positions_Short_All,Dealer_Positions_Spread_All,"
    "Asset_Mgr_Positions_Long_All,Asset_Mgr_Positions_Short_All,Asset_Mgr_Positions_Spread_All,"
    "Lev_Money_Positions_Long_All,Lev_Money_Positions_Short_All,Lev_Money_Positions_Spread_All,"
    "Other_Rept_Positions_Long_All,Other_Rept_Positions_Short_All,Other_Rept_Positions_Spread_All,"
    "NonRept_Positions_Long_All,NonRept_Positions_Short_All"
)
ROW = (
    '"EURO FX - CHICAGO MERCANTILE EXCHANGE",2026-12-01,10000,'
    "1000,900,100,2000,1800,200,3000,2500,100,1000,900,50,500,600"
)
NOW = "2026-12-08T12:00:00Z"


class CFTCTFFPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = MGXIntegratedStore.create_new(Path(self.temp.name) / "mgx.sqlite3")
        self.raw = HEADER + "\n" + ROW + "\n"
        self.report = import_tff_futures_only_csv(self.raw, imported_at_utc=NOW)

    def tearDown(self):
        self.temp.cleanup()

    def test_persists_and_loads_hash_addressed_import_with_fail_closed_source(self):
        result = persist_cftc_tff_import(self.store, self.report, actor_ref="local-operator")
        self.assertEqual(result.snapshot_count, 5)
        self.assertEqual(result.source_status, "REGISTERED_UNVERIFIED")
        self.assertEqual(result.source_health_state, "SOURCE_UNREVIEWED")
        self.assertEqual(result.provenance_status, "UNVERIFIED_IMPORT")
        self.assertEqual(result.trade_signal, "NO_TRADE")
        self.assertFalse(result.execution_allowed)
        payload = load_persisted_cftc_tff_import(self.store, raw_sha256=self.report.raw_sha256)
        self.assertEqual(payload["snapshot_count"], 5)
        self.assertEqual(payload["raw_sha256"], self.report.raw_sha256)
        self.assertFalse(payload["publication_timestamp_verified"])
        self.assertFalse(payload["source_health_observation_created"])
        self.assertTrue(self.store.verify())
        self.assertTrue(self.store.sources.verify())

    def test_reimport_is_idempotent_and_does_not_duplicate_journal_event(self):
        first = persist_cftc_tff_import(self.store, self.report, actor_ref="local-operator")
        before = self.store.phase3.count
        second = persist_cftc_tff_import(self.store, self.report, actor_ref="local-operator")
        self.assertEqual(first.event_hash, second.event_hash)
        self.assertEqual(before, self.store.phase3.count)
        self.assertEqual(self.store.sources.event_count, 1)

    def test_rejects_modified_or_unsafe_report_metadata(self):
        with self.assertRaisesRegex(CFTCPersistenceError, "unsafe_import_report_state"):
            persist_cftc_tff_import(
                self.store, replace(self.report, execution_allowed=True),
                actor_ref="local-operator",
            )
        with self.assertRaisesRegex(CFTCPersistenceError, "actor_ref_invalid"):
            persist_cftc_tff_import(self.store, self.report, actor_ref=" ")

    def test_rejects_wrong_dataset_identity_and_missing_import(self):
        with self.assertRaisesRegex(CFTCPersistenceError, "unexpected_cftc_dataset_identity"):
            persist_cftc_tff_import(
                self.store, replace(self.report, dataset_id="wrong"),
                actor_ref="local-operator",
            )
        with self.assertRaisesRegex(CFTCPersistenceError, "cftc_import_not_found"):
            load_persisted_cftc_tff_import(self.store, raw_sha256="a" * 64)

    def test_rejects_unexpected_existing_source_contract(self):
        from dataclasses import replace
        from mgx.gfimac import CostClass, SourceContract, SourceStatus
        wrong = SourceContract(
            source_id="CFTC_TFF_WEEKLY", provider_name="Wrong",
            source_type="official_weekly_aggregate_positioning",
            official_url="https://example.test", data_categories=("institutional_positioning",),
            terms_reference="https://example.test", cost_class=CostClass.FREE,
            rate_limit_reference="offline", coverage=("CFTC_TFF_FUTURES_ONLY",),
            auth_method="none", update_cadence_seconds=604800,
            status=SourceStatus.REGISTERED_UNVERIFIED,
        )
        self.store.sources.register(
            wrong, expected_revision=0, event_id="wrong-source",
            actor_ref="test", recorded_at_utc=NOW, idempotency_key="wrong-source",
        )
        with self.assertRaisesRegex(CFTCPersistenceError, "cftc_source_contract_mismatch"):
            persist_cftc_tff_import(self.store, self.report, actor_ref="local-operator")


if __name__ == "__main__":
    unittest.main()
