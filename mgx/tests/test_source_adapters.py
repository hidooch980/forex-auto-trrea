import unittest
from dataclasses import replace

from mgx.source_adapters import (
    ProviderRecord, ProviderRecordError, canonical_payload_sha256,
    validate_provider_record,
)
from mgx.source_registry import CANDIDATE_SOURCES


class ProviderRecordContractTests(unittest.TestCase):
    def setUp(self):
        candidate = CANDIDATE_SOURCES[0]
        self.source = replace(
            candidate, status="TESTED", terms_reviewed=True,
            connectivity_verified=True, verification_evidence_id="verification-42",
            last_verified_at_utc="2026-12-11T09:00:00Z",
        )
        payload = {"currency": "USD", "rate": 4.25, "event": "policy_rate"}
        self.record = ProviderRecord(
            source_id=self.source.source_id,
            record_id="record-001",
            category="macro",
            instrument_id="USD",
            observed_at_utc="2026-12-11T09:59:00Z",
            received_at_utc="2026-12-11T09:59:10Z",
            payload=payload,
            payload_sha256=canonical_payload_sha256(payload),
            evidence_ref="operator-evidence-001",
            published_at_utc="2026-12-11T09:58:00Z",
        )

    def validate(self, record=None, source=None, **kwargs):
        return validate_provider_record(
            record or self.record, source or self.source,
            now_utc=kwargs.get("now_utc", "2026-12-11T10:00:00Z"),
            max_age_seconds=kwargs.get("max_age_seconds", 300),
        )

    def test_valid_reviewed_provider_record_is_accepted(self):
        self.assertEqual(self.validate(), self.record)

    def test_unconfigured_candidate_cannot_ingest(self):
        with self.assertRaisesRegex(ProviderRecordError, "not verified"):
            self.validate(source=CANDIDATE_SOURCES[0])

    def test_source_identity_and_category_must_match(self):
        with self.assertRaisesRegex(ProviderRecordError, "source_id"):
            self.validate(record=replace(self.record, source_id="unknown"))
        with self.assertRaisesRegex(ProviderRecordError, "category"):
            self.validate(record=replace(self.record, category="crypto_market"))

    def test_payload_digest_is_verified(self):
        with self.assertRaisesRegex(ProviderRecordError, "SHA-256"):
            self.validate(record=replace(self.record, payload_sha256="0" * 64))

    def test_stale_and_future_observations_are_rejected(self):
        stale = replace(self.record, observed_at_utc="2026-12-11T09:00:00Z")
        with self.assertRaisesRegex(ProviderRecordError, "stale"):
            self.validate(record=stale)
        future = replace(self.record, observed_at_utc="2026-12-11T10:05:00Z")
        with self.assertRaisesRegex(ProviderRecordError, "after receipt time"):
            self.validate(record=future)

    def test_non_utc_timestamps_are_rejected(self):
        with self.assertRaisesRegex(ProviderRecordError, "must be UTC"):
            self.validate(record=replace(self.record, received_at_utc="2026-12-11T10:00:00+02:00"))

    def test_receipt_time_cannot_be_unreasonably_future(self):
        future = replace(self.record, received_at_utc="2026-12-11T10:05:00Z")
        with self.assertRaisesRegex(ProviderRecordError, "received_at_utc is in the future"):
            self.validate(record=future)

    def test_payload_must_be_finite_json(self):
        with self.assertRaisesRegex(ProviderRecordError, "finite JSON"):
            canonical_payload_sha256({"bad": float("nan")})

    def test_invalid_freshness_policy_is_rejected(self):
        with self.assertRaisesRegex(ProviderRecordError, "time-window"):
            self.validate(max_age_seconds=0)


if __name__ == "__main__":
    unittest.main()
