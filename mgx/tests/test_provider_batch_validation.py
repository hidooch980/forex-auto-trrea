from __future__ import annotations

import unittest
from dataclasses import replace

from mgx.gfimac import CostClass, DataRecord, DataStatus, SourceContract, SourceStatus
from mgx.provider_adapter import (
    ProviderAdapterError, ProviderBatch, ProviderRequest, validate_provider_batch,
)


AS_OF = "2026-12-07T12:00:10Z"
RECEIVED = "2026-12-07T12:00:09Z"


def source(*, status=SourceStatus.REVIEWED):
    return SourceContract(
        source_id="fx-feed", provider_name="Reviewed Example Feed",
        source_type="market_data", official_url="https://feed.example.test/data",
        data_categories=("spot_quote",), terms_reference="https://feed.example.test/terms",
        cost_class=CostClass.FREE, rate_limit_reference="published quota",
        coverage=("EURUSD",), auth_method="api_key", update_cadence_seconds=1,
        status=status,
        reviewed_at_utc="2026-12-07T11:00:00Z" if status is SourceStatus.REVIEWED else None,
    )


def request(**changes):
    value = ProviderRequest(
        request_id="req-001", symbol="EURUSD", asset_class="FX",
        category="spot_quote", market_scope="BROKER_A_SPOT",
        as_of_utc=AS_OF, max_age_seconds=30,
    )
    return replace(value, **changes)


def record(**changes):
    value = DataRecord(
        record_id="quote-001", source_id="fx-feed", source_version="v1",
        symbol="EURUSD", asset_class="FX", category="spot_quote",
        event_time_utc="2026-12-07T12:00:05Z",
        receive_time_utc="2026-12-07T12:00:06Z",
        processing_time_utc="2026-12-07T12:00:07Z",
        timezone_name="UTC", value=1.105, unit="price",
        quality_status=DataStatus.VALID,
        confidence_metadata={"method": "provider_observation"},
        version="1", market_scope="BROKER_A_SPOT", rights_basis="reviewed_terms",
    )
    return replace(value, **changes)


def batch(*records, **changes):
    value = ProviderBatch(
        request_id="req-001", source_id="fx-feed", source_revision=3,
        adapter_id="example-fx-adapter", adapter_version="1.0.0",
        source_version="v1", rights_basis="reviewed_terms",
        received_at_utc=RECEIVED, complete=True, records=tuple(records),
    )
    return replace(value, **changes)


class ProviderBatchValidationTests(unittest.TestCase):
    def validate(self, value=None, *, req=None, src=None, revision=3):
        return validate_provider_batch(
            value or batch(record()), request=req or request(),
            source=src or source(), expected_source_revision=revision,
        )

    def test_complete_valid_batch_is_eligible(self):
        report = self.validate()
        self.assertEqual(report.disposition, "ACCEPTED")
        self.assertEqual(report.accepted_record_ids, ("quote-001",))
        self.assertEqual(report.rejected_records, ())
        self.assertTrue(report.promotion_eligible)

    def test_incomplete_batch_is_never_promotion_eligible(self):
        report = self.validate(batch(record(), complete=False))
        self.assertEqual(report.disposition, "PARTIAL")
        self.assertFalse(report.promotion_eligible)

    def test_unreviewed_source_is_rejected_before_records(self):
        with self.assertRaisesRegex(ProviderAdapterError, "source_must_be_reviewed"):
            self.validate(src=source(status=SourceStatus.REGISTERED_UNVERIFIED))

    def test_wrong_expected_source_revision_is_rejected(self):
        with self.assertRaisesRegex(ProviderAdapterError, "revision_mismatch"):
            self.validate(revision=2)

    def test_request_id_mismatch_is_rejected(self):
        with self.assertRaisesRegex(ProviderAdapterError, "request_id_mismatch"):
            self.validate(req=request(request_id="other-request"))

    def test_source_id_mismatch_is_rejected(self):
        with self.assertRaisesRegex(ProviderAdapterError, "source_id_mismatch"):
            self.validate(batch(record(), source_id="other-feed"))

    def test_future_batch_receive_time_is_rejected(self):
        with self.assertRaisesRegex(ProviderAdapterError, "received_in_future"):
            self.validate(batch(record(), received_at_utc="2026-12-07T12:00:11Z"))

    def test_unverified_rights_basis_is_rejected(self):
        with self.assertRaisesRegex(ProviderAdapterError, "rights_basis_unverified"):
            self.validate(batch(record(rights_basis="UNKNOWN"), rights_basis="UNKNOWN"))

    def test_stale_record_is_quarantined_and_batch_not_eligible(self):
        report = self.validate(batch(record(event_time_utc="2026-12-07T11:00:00Z")))
        self.assertEqual(report.disposition, "REJECTED")
        self.assertEqual(report.rejected_records[0][1], "record_stale")
        self.assertFalse(report.promotion_eligible)

    def test_duplicate_record_ids_are_all_rejected(self):
        report = self.validate(batch(record(), record()))
        self.assertEqual(report.disposition, "REJECTED")
        self.assertEqual(len(report.rejected_records), 2)
        self.assertTrue(all(reason == "duplicate_record_id" for _, reason in report.rejected_records))
        self.assertFalse(report.promotion_eligible)

    def test_symbol_mismatch_is_rejected(self):
        report = self.validate(batch(record(symbol="GBPUSD")))
        self.assertEqual(report.disposition, "REJECTED")
        self.assertEqual(report.rejected_records[0][1], "record_symbol_mismatch")

    def test_market_scope_mismatch_is_rejected(self):
        report = self.validate(batch(record(market_scope="OTHER_SCOPE")))
        self.assertEqual(report.disposition, "REJECTED")
        self.assertEqual(report.rejected_records[0][1], "record_market_scope_mismatch")

    def test_receive_after_batch_is_rejected(self):
        report = self.validate(batch(record(
            receive_time_utc="2026-12-07T12:00:09.500000Z",
            processing_time_utc="2026-12-07T12:00:09.600000Z",
        )))
        self.assertEqual(report.disposition, "REJECTED")
        self.assertEqual(report.rejected_records[0][1], "record_received_after_batch")

    def test_processing_before_receive_is_rejected(self):
        report = self.validate(batch(record(processing_time_utc="2026-12-07T12:00:05Z")))
        self.assertEqual(report.disposition, "REJECTED")
        self.assertEqual(report.rejected_records[0][1], "receive_time_after_processing_time")

    def test_invalid_quality_status_is_rejected(self):
        report = self.validate(batch(record(quality_status=DataStatus.STALE)))
        self.assertEqual(report.disposition, "REJECTED")
        self.assertEqual(report.rejected_records[0][1], "record_quality_not_acceptable")

    def test_partial_record_rejection_blocks_entire_batch_promotion(self):
        good = record(record_id="good")
        bad = record(record_id="bad", symbol="GBPUSD")
        report = self.validate(batch(good, bad))
        self.assertEqual(report.disposition, "PARTIAL")
        self.assertEqual(report.accepted_record_ids, ("good",))
        self.assertFalse(report.promotion_eligible)

    def test_non_tuple_records_are_rejected(self):
        with self.assertRaisesRegex(ProviderAdapterError, "records_must_be_nonempty_tuple"):
            self.validate(batch(record(), records=[record()]))

    def test_boolean_revision_is_not_accepted_as_integer(self):
        with self.assertRaisesRegex(ProviderAdapterError, "revision_mismatch"):
            self.validate(batch(record(), source_revision=True))

    def test_boolean_freshness_limit_is_rejected(self):
        with self.assertRaisesRegex(ProviderAdapterError, "max_age_seconds"):
            self.validate(req=request(max_age_seconds=True))


if __name__ == "__main__":
    unittest.main()
