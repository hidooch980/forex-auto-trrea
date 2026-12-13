import unittest

from mgx.cftc_bpr_import import import_bpr_table_text
from mgx.cftc_bpr_gfimac import to_gfimac_data_records
from mgx.gfimac import DataStatus, FreshnessPolicy, fuse_evidence

NOW = "2026-12-08T12:00:00Z"
TABLE = """COMMODITY | BANK TYPE | BANK COUNT | LONG FUTURES | % | SHORT FUTURES | % | OPEN INTEREST
CBT TEST CONTRACT | U.S. | 4 | 100 | 10.0 | 50 | 5.0 | 1000
NON U.S. | 6 | 200 | 20.0 | 100 | 10.0 |
 | 10 | 300 | 30.0 | 150 | 15.0 |
"""


def sample_report():
    return import_bpr_table_text(TABLE, report_date="12/01/2026", imported_at_utc=NOW)


class CFTCBPRGfimacAdapterTests(unittest.TestCase):
    def convert(self, **overrides):
        args = {
            "publication_time_utc": "2026-12-04T15:00:00Z",
            "retrieved_at_utc": "2026-12-04T15:01:00Z",
            "processed_at_utc": "2026-12-04T15:02:00Z",
        }
        args.update(overrides)
        return to_gfimac_data_records(sample_report(), **args)

    def test_records_are_unverified_monthly_futures_aggregates(self):
        records = self.convert()
        self.assertEqual(len(records), 1)
        record = records[0]
        self.assertEqual(record.symbol, "CBT TEST CONTRACT")
        self.assertEqual(record.asset_class, "FUTURES")
        self.assertEqual(record.category, "derivatives_positioning")
        self.assertEqual(record.quality_status, DataStatus.UNVERIFIED)
        self.assertEqual(record.market_scope, "CFTC_BANK_AGGREGATES_ONLY")
        self.assertEqual(record.rights_basis, "UNVERIFIED")
        self.assertEqual(record.event_time_utc, "2026-12-04T15:00:00Z")
        self.assertEqual(record.value["report_frequency"], "MONTHLY")
        self.assertFalse(record.value["is_live_otc_fx"])
        self.assertFalse(record.confidence_metadata["symbol_mapping_applied"])

    def test_import_time_is_not_substituted_for_publication_time(self):
        with self.assertRaisesRegex(TypeError, "publication_time_utc"):
            to_gfimac_data_records(
                sample_report(), retrieved_at_utc="2026-12-04T15:01:00Z",
                processed_at_utc="2026-12-04T15:02:00Z",
            )

    def test_rejects_timestamp_order_and_pre_report_publication(self):
        with self.assertRaisesRegex(ValueError, "publication_after_retrieval"):
            self.convert(retrieved_at_utc="2026-12-04T14:59:00Z")
        with self.assertRaisesRegex(ValueError, "publication_time_before_report_date"):
            self.convert(publication_time_utc="2026-11-30T15:00:00Z")

    def test_unverified_bpr_record_is_rejected_by_gfimac_fusion(self):
        record = self.convert()[0]
        result = fuse_evidence(
            (record,),
            policies={"derivatives_positioning": FreshnessPolicy("derivatives_positioning", 86400)},
            as_of_utc="2026-12-05T00:00:00Z",
        )
        self.assertEqual(result.accepted_record_ids, ())
        self.assertEqual(result.rejected_record_ids, (record.record_id,))
        self.assertEqual(result.status, "INSUFFICIENT_DATA")

    def test_exact_record_identity_is_stable(self):
        first, second = self.convert(), self.convert()
        self.assertEqual(first[0].record_id, second[0].record_id)


if __name__ == "__main__":
    unittest.main()
