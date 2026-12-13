import unittest
from dataclasses import replace

from mgx.cftc_positioning import (
    CFTCPositioningError,
    CFTCPositioningRecord,
    POSITION_FIELDS,
)
from mgx.gfimac import DataStatus, FreshnessPolicy, assess_record


def valid_row():
    row = {
        "market_and_exchange_names": "EURO FX - CHICAGO MERCANTILE EXCHANGE",
        "report_date_as_yyyy_mm_dd": "2026-12-01T00:00:00.000",
    }
    row.update({field: "123" for field in POSITION_FIELDS})
    return row


def valid_record():
    return CFTCPositioningRecord.from_tff_row(
        valid_row(),
        publication_time_utc="2026-12-04T15:30:00Z",
        retrieved_at_utc="2026-12-04T15:31:00Z",
        processed_at_utc="2026-12-04T15:31:01Z",
    )


class CFTCPositioningTests(unittest.TestCase):
    def test_normalizes_report_period_and_keeps_three_clock_times_distinct(self):
        record = valid_record()
        evidence = record.to_evidence_dict()
        self.assertEqual(evidence["report_period_date"], "2026-12-01")
        self.assertEqual(evidence["publication_time_utc"], "2026-12-04T15:30:00Z")
        self.assertEqual(evidence["retrieved_at_utc"], "2026-12-04T15:31:00Z")
        self.assertEqual(evidence["processed_at_utc"], "2026-12-04T15:31:01Z")
        self.assertFalse(evidence["is_live_otc_fx"])
        self.assertFalse(evidence["is_complete_market_report"])

    def test_gfimac_adapter_is_explicitly_unverified_and_does_not_map_symbol(self):
        record = valid_record()
        gf_record = record.to_gfimac_data_record()
        self.assertEqual(gf_record.symbol, record.market_name)
        self.assertEqual(gf_record.asset_class, "FUTURES")
        self.assertEqual(gf_record.market_scope, "CME_LISTED_FUTURES_ONLY")
        self.assertEqual(gf_record.quality_status, DataStatus.UNVERIFIED)
        self.assertEqual(gf_record.rights_basis, "UNVERIFIED")
        self.assertFalse(gf_record.confidence_metadata["symbol_mapping_applied"])
        status = assess_record(
            gf_record,
            policy=FreshnessPolicy("derivatives_positioning", 365 * 24 * 60 * 60),
            as_of_utc="2026-12-05T00:00:00Z",
        )
        self.assertEqual(status, DataStatus.UNVERIFIED)

    def test_gfimac_adapter_has_stable_identity(self):
        record = valid_record()
        self.assertEqual(
            record.to_gfimac_data_record().record_id,
            record.to_gfimac_data_record().record_id,
        )

    def test_rejects_missing_position_field(self):
        row = valid_row()
        row.pop("dealer_positions_long_all")
        with self.assertRaisesRegex(CFTCPositioningError, "dealer_positions_long_all"):
            CFTCPositioningRecord.from_tff_row(
                row,
                publication_time_utc="2026-12-04T15:30:00Z",
                retrieved_at_utc="2026-12-04T15:31:00Z",
                processed_at_utc="2026-12-04T15:31:01Z",
            )

    def test_rejects_negative_fractional_and_boolean_counts(self):
        for value in ("-1", "1.5", True, None):
            with self.subTest(value=value):
                row = valid_row()
                row["open_interest_all"] = value
                with self.assertRaises(CFTCPositioningError):
                    CFTCPositioningRecord.from_tff_row(
                        row,
                        publication_time_utc="2026-12-04T15:30:00Z",
                        retrieved_at_utc="2026-12-04T15:31:00Z",
                        processed_at_utc="2026-12-04T15:31:01Z",
                    )

    def test_rejects_retrieval_before_publication(self):
        with self.assertRaisesRegex(CFTCPositioningError, "retrieval_precedes_publication"):
            CFTCPositioningRecord.from_tff_row(
                valid_row(),
                publication_time_utc="2026-12-04T15:30:00Z",
                retrieved_at_utc="2026-12-04T15:29:00Z",
                processed_at_utc="2026-12-04T15:31:00Z",
            )

    def test_rejects_processing_before_retrieval(self):
        with self.assertRaisesRegex(CFTCPositioningError, "processing_precedes_retrieval"):
            CFTCPositioningRecord.from_tff_row(
                valid_row(),
                publication_time_utc="2026-12-04T15:30:00Z",
                retrieved_at_utc="2026-12-04T15:31:00Z",
                processed_at_utc="2026-12-04T15:30:30Z",
            )

    def test_rejects_publication_before_report_period(self):
        with self.assertRaisesRegex(CFTCPositioningError, "publication_precedes_report_period"):
            CFTCPositioningRecord.from_tff_row(
                valid_row(),
                publication_time_utc="2026-11-30T15:30:00Z",
                retrieved_at_utc="2026-12-04T15:31:00Z",
                processed_at_utc="2026-12-04T15:31:01Z",
            )

    def test_validation_prevents_live_or_complete_claims(self):
        record = valid_record()
        with self.assertRaisesRegex(CFTCPositioningError, "sample_cannot_claim"):
            replace(record, live_otc_fx=True).validate()
        with self.assertRaisesRegex(CFTCPositioningError, "sample_cannot_claim"):
            replace(record, complete_market_report=True).validate()

    def test_validation_rejects_unexpected_or_missing_position_keys(self):
        record = valid_record()
        altered = dict(record.positions)
        altered.pop("asset_mgr_positions_long")
        with self.assertRaisesRegex(CFTCPositioningError, "position_fields_incomplete"):
            replace(record, positions=altered).validate()


if __name__ == "__main__":
    unittest.main()
