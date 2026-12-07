from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from dataclasses import replace

from mgx.gfimac import (
    CostClass, DataRecord, DataStatus, FreshnessPolicy, SourceContract, SourceStatus,
)
from mgx.integrated_store import MGXIntegratedStore
from mgx.source_health import ObservationOutcome
from mgx.provider_adapter import (
    ProviderAdapterError, ProviderBatch, ProviderRequest, validate_provider_batch,
)


def reviewed_source(status=SourceStatus.REVIEWED):
    return SourceContract(
        source_id="feed-a", provider_name="Reviewed Fixture",
        source_type="market_data", official_url="https://example.test/data",
        data_categories=("spot_quote",), terms_reference="https://example.test/terms",
        cost_class=CostClass.FREE, rate_limit_reference="published quota",
        coverage=("EURUSD",), auth_method="none", update_cadence_seconds=60,
        status=status,
        reviewed_at_utc="2026-12-05T00:00:00Z" if status is SourceStatus.REVIEWED else None,
    )


def request(**changes):
    values = dict(
        request_id="req-1", symbol="EURUSD", asset_class="FX",
        category="spot_quote", market_scope="BROKER_A_SPOT",
        as_of_utc="2026-12-05T00:00:10Z", max_age_seconds=30,
    )
    values.update(changes)
    return ProviderRequest(**values)


def record(record_id="r1", **changes):
    values = dict(
        record_id=record_id, source_id="feed-a", source_version="v1",
        symbol="EURUSD", asset_class="FX", category="spot_quote",
        event_time_utc="2026-12-05T00:00:05Z",
        receive_time_utc="2026-12-05T00:00:06Z",
        processing_time_utc="2026-12-05T00:00:07Z",
        timezone_name="UTC", value=1.1, unit="price",
        quality_status=DataStatus.VALID,
        confidence_metadata={"method": "direct"},
        version="1", market_scope="BROKER_A_SPOT", rights_basis="public_terms",
    )
    values.update(changes)
    return DataRecord(**values)


def batch(*records, complete=True, **changes):
    values = dict(
        request_id="req-1", source_id="feed-a", source_revision=1,
        adapter_id="fixture-adapter", adapter_version="1.0",
        source_version="v1", rights_basis="public_terms",
        received_at_utc="2026-12-05T00:00:08Z",
        complete=complete, records=tuple(records),
    )
    values.update(changes)
    return ProviderBatch(**values)


class ProviderAdapterContractTests(unittest.TestCase):
    def test_complete_reviewed_batch_is_accepted_for_downstream_evaluation(self):
        report = validate_provider_batch(
            batch(record()), request=request(), source=reviewed_source(),
            expected_source_revision=1,
        )
        self.assertEqual(report.disposition, "ACCEPTED")
        self.assertTrue(report.promotion_eligible)
        self.assertEqual(report.accepted_record_ids, ("r1",))
        self.assertEqual(report.rejected_records, ())

    def test_incomplete_or_partially_invalid_batch_cannot_be_promoted(self):
        incomplete = validate_provider_batch(
            batch(record(), complete=False), request=request(),
            source=reviewed_source(), expected_source_revision=1,
        )
        self.assertEqual(incomplete.disposition, "PARTIAL")
        self.assertFalse(incomplete.promotion_eligible)

        mixed = validate_provider_batch(
            batch(record(), record("r2", symbol="GBPUSD")),
            request=request(), source=reviewed_source(), expected_source_revision=1,
        )
        self.assertEqual(mixed.disposition, "PARTIAL")
        self.assertEqual(mixed.accepted_record_ids, ("r1",))
        self.assertFalse(mixed.promotion_eligible)
        self.assertEqual(mixed.rejected_records[0][1], "record_symbol_mismatch")

    def test_no_valid_records_means_rejected(self):
        report = validate_provider_batch(
            batch(record(symbol="GBPUSD")), request=request(),
            source=reviewed_source(), expected_source_revision=1,
        )
        self.assertEqual(report.disposition, "REJECTED")
        self.assertFalse(report.promotion_eligible)

    def test_unreviewed_source_and_revision_mismatch_fail_closed(self):
        with self.assertRaisesRegex(ProviderAdapterError, "source_must_be_reviewed"):
            validate_provider_batch(
                batch(record()), request=request(),
                source=reviewed_source(SourceStatus.REGISTERED_UNVERIFIED),
                expected_source_revision=1,
            )
        with self.assertRaisesRegex(ProviderAdapterError, "revision_mismatch"):
            validate_provider_batch(
                batch(record()), request=request(), source=reviewed_source(),
                expected_source_revision=2,
            )

    def test_request_source_and_rights_contract_mismatches_rejected(self):
        with self.assertRaisesRegex(ProviderAdapterError, "request_id_mismatch"):
            validate_provider_batch(
                batch(record()), request=request(request_id="other"),
                source=reviewed_source(), expected_source_revision=1,
            )
        with self.assertRaisesRegex(ProviderAdapterError, "source_id_mismatch"):
            validate_provider_batch(
                batch(record(), source_id="other"), request=request(),
                source=reviewed_source(), expected_source_revision=1,
            )
        with self.assertRaisesRegex(ProviderAdapterError, "rights_basis_unverified"):
            validate_provider_batch(
                batch(record(), rights_basis="UNVERIFIED"), request=request(),
                source=reviewed_source(), expected_source_revision=1,
            )

    def test_stale_future_and_invalid_quality_records_are_rejected(self):
        stale = record(
            event_time_utc="2026-12-04T23:00:00Z",
            receive_time_utc="2026-12-05T00:00:06Z",
        )
        bad_quality = record("bad-quality", quality_status=DataStatus.UNVERIFIED)
        report = validate_provider_batch(
            batch(stale, bad_quality), request=request(),
            source=reviewed_source(), expected_source_revision=1,
        )
        self.assertEqual(report.disposition, "REJECTED")
        self.assertEqual(
            {reason for _, reason in report.rejected_records},
            {"record_stale", "record_quality_not_acceptable"},
        )

    def test_duplicate_record_ids_are_rejected(self):
        report = validate_provider_batch(
            batch(record(), record()), request=request(),
            source=reviewed_source(), expected_source_revision=1,
        )
        self.assertEqual(report.disposition, "REJECTED")
        self.assertEqual(report.accepted_record_ids, ())
        self.assertEqual(
            report.rejected_records,
            (("r1", "duplicate_record_id"), ("r1", "duplicate_record_id")),
        )

    def test_integrated_store_uses_exact_persistent_source_revision(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = MGXIntegratedStore.create_new(Path(tmp) / "mgx.sqlite3")
            store.sources.register(
                reviewed_source(), event_id="register", actor_ref="test",
                recorded_at_utc="2026-12-05T00:00:00Z",
                idempotency_key="register-idem",
            )
            report = store.validate_provider_batch(batch(record()), request=request())
            self.assertTrue(report.promotion_eligible)
            self.assertEqual(report.source_revision, 1)
            with self.assertRaisesRegex(ProviderAdapterError, "revision_mismatch"):
                store.validate_provider_batch(
                    batch(record(), source_revision=2), request=request(),
                )

    def test_validated_batch_is_persisted_idempotently_without_claiming_source_health(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = MGXIntegratedStore.create_new(Path(tmp) / "mgx.sqlite3")
            store.sources.register(
                reviewed_source(), event_id="register", actor_ref="test",
                recorded_at_utc="2026-12-05T00:00:00Z",
                idempotency_key="register-idem",
            )
            first = store.ingest_provider_batch(
                batch(record()), request=request(), actor_ref="test-operator",
                recorded_at_utc="2026-12-05T00:00:09Z",
            )
            second = store.ingest_provider_batch(
                batch(record()), request=request(), actor_ref="test-operator",
                recorded_at_utc="2026-12-05T00:00:09Z",
            )
            self.assertTrue(first.persisted)
            self.assertTrue(first.validation.promotion_eligible)
            self.assertEqual(first.event.event_type, "market_data_batch")
            self.assertEqual(first.event.sequence, second.event.sequence)
            self.assertEqual(store.phase3.count, 1)
            self.assertEqual(len(store.list_provider_batches()), 1)
            self.assertEqual(
                store.sources.health("feed-a", as_of_utc="2026-12-05T00:00:10Z").state,
                "NO_OBSERVATION",
            )

    def test_persisted_provider_records_replay_through_strict_gfimac_health_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = MGXIntegratedStore.create_new(Path(tmp) / "mgx.sqlite3")
            store.sources.register(
                reviewed_source(), event_id="register", actor_ref="test",
                recorded_at_utc="2026-12-05T00:00:00Z",
                idempotency_key="register-idem",
            )
            store.ingest_provider_batch(
                batch(record()), request=request(), actor_ref="test-operator",
                recorded_at_utc="2026-12-05T00:00:09Z",
            )
            loaded = store.load_provider_records(as_of_utc="2026-12-05T00:00:10Z")
            self.assertEqual(len(loaded), 1)
            policies = {"spot_quote": FreshnessPolicy("spot_quote", 30)}
            blocked = store.fuse_persisted_gfimac_evidence(
                policies=policies, as_of_utc="2026-12-05T00:00:10Z",
            )
            self.assertEqual(blocked.status, "INSUFFICIENT_DATA")

            store.sources.observe(
                source_id="feed-a", outcome=ObservationOutcome.SUCCESS,
                observed_at_utc="2026-12-05T00:00:09Z", latency_ms=50,
                event_id="health", actor_ref="test-operator",
                recorded_at_utc="2026-12-05T00:00:09Z",
                idempotency_key="health-idem",
            )
            accepted = store.fuse_persisted_gfimac_evidence(
                policies=policies, as_of_utc="2026-12-05T00:00:10Z",
            )
            self.assertEqual(accepted.status, "VALID")

    def test_provider_record_replay_paginates_all_journal_pages(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = MGXIntegratedStore.create_new(Path(tmp) / "mgx.sqlite3")
            store.sources.register(
                reviewed_source(), event_id="register", actor_ref="test",
                recorded_at_utc="2026-12-05T00:00:00Z",
                idempotency_key="register-idem",
            )
            store.ingest_provider_batch(
                batch(record("r1")), request=request(), actor_ref="test-operator",
                recorded_at_utc="2026-12-05T00:00:09Z",
            )
            store.ingest_provider_batch(
                batch(record("r2", value=1.1001)), request=request(),
                actor_ref="test-operator", recorded_at_utc="2026-12-05T00:00:10Z",
            )
            replayed = store.load_provider_records(as_of_utc="2026-12-05T00:00:10Z", page_size=1)
            self.assertEqual([item.record_id for item in replayed], ["r1", "r2"])

    def test_partial_or_invalid_batch_is_never_persisted(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = MGXIntegratedStore.create_new(Path(tmp) / "mgx.sqlite3")
            store.sources.register(
                reviewed_source(), event_id="register", actor_ref="test",
                recorded_at_utc="2026-12-05T00:00:00Z",
                idempotency_key="register-idem",
            )
            result = store.ingest_provider_batch(
                batch(record(), complete=False), request=request(),
                actor_ref="test-operator", recorded_at_utc="2026-12-05T00:00:09Z",
            )
            self.assertFalse(result.persisted)
            self.assertIsNone(result.event)
            self.assertEqual(result.validation.disposition, "PARTIAL")
            self.assertEqual(store.phase3.count, 0)

    def test_provider_batch_cannot_be_journaled_before_its_receive_time(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = MGXIntegratedStore.create_new(Path(tmp) / "mgx.sqlite3")
            store.sources.register(
                reviewed_source(), event_id="register", actor_ref="test",
                recorded_at_utc="2026-12-05T00:00:00Z",
                idempotency_key="register-idem",
            )
            with self.assertRaisesRegex(ValueError, "record_time_before"):
                store.ingest_provider_batch(
                    batch(record()), request=request(), actor_ref="test-operator",
                    recorded_at_utc="2026-12-05T00:00:07Z",
                )
            self.assertEqual(store.phase3.count, 0)

    def test_adapter_identifiers_cannot_carry_freeform_secret_text(self):
        with self.assertRaisesRegex(ProviderAdapterError, "nonsecret_identifier"):
            validate_provider_batch(
                batch(record(), adapter_id="Bearer secret-token"),
                request=request(), source=reviewed_source(),
                expected_source_revision=1,
            )

    def test_invalid_request_and_batch_envelopes_fail_closed(self):
        with self.assertRaisesRegex(ProviderAdapterError, "max_age_seconds"):
            validate_provider_batch(
                batch(record()), request=request(max_age_seconds=True),
                source=reviewed_source(), expected_source_revision=1,
            )
        with self.assertRaisesRegex(ProviderAdapterError, "received_in_future"):
            validate_provider_batch(
                batch(record(), received_at_utc="2026-12-05T00:00:11Z"),
                request=request(), source=reviewed_source(), expected_source_revision=1,
            )


    def test_replay_excludes_provider_batches_recorded_after_as_of(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = MGXIntegratedStore.create_new(Path(tmp) / "mgx.sqlite3")
            store.sources.register(
                reviewed_source(), event_id="register", actor_ref="test",
                recorded_at_utc="2026-12-05T00:00:00Z",
                idempotency_key="register-idem",
            )
            store.ingest_provider_batch(
                batch(record()), request=request(), actor_ref="test-operator",
                recorded_at_utc="2026-12-05T00:00:09Z",
            )
            self.assertEqual(
                store.load_provider_records(as_of_utc="2026-12-05T00:00:08Z"), (),
            )
            self.assertEqual(
                len(store.load_provider_records(as_of_utc="2026-12-05T00:00:10Z")), 1,
            )

    def test_replay_uses_source_revision_known_at_historical_as_of(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = MGXIntegratedStore.create_new(Path(tmp) / "mgx.sqlite3")
            store.sources.register(
                reviewed_source(), event_id="register", actor_ref="test",
                recorded_at_utc="2026-12-05T00:00:00Z",
                idempotency_key="register-idem",
            )
            store.ingest_provider_batch(
                batch(record()), request=request(), actor_ref="test-operator",
                recorded_at_utc="2026-12-05T00:00:09Z",
            )
            revised = replace(
                reviewed_source(), provider_name="Revised Fixture",
                reviewed_at_utc="2026-12-05T00:00:11Z",
            )
            store.sources.register(
                revised, expected_revision=1, event_id="revise",
                actor_ref="test", recorded_at_utc="2026-12-05T00:00:11Z",
                idempotency_key="revise-idem",
            )
            historical = store.load_provider_records(
                as_of_utc="2026-12-05T00:00:10Z",
            )
            current = store.load_provider_records(
                as_of_utc="2026-12-05T00:00:12Z",
            )
            self.assertEqual(len(historical), 1)
            self.assertEqual(current, ())



    def test_batch_journal_time_cannot_precede_record_processing_time(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = MGXIntegratedStore.create_new(Path(tmp) / "mgx.sqlite3")
            store.sources.register(
                reviewed_source(), event_id="register", actor_ref="test",
                recorded_at_utc="2026-12-05T00:00:00Z",
                idempotency_key="register-idem",
            )
            later_processed = record(
                processing_time_utc="2026-12-05T00:00:09Z",
            )
            with self.assertRaisesRegex(ValueError, "before_record_processing"):
                store.ingest_provider_batch(
                    batch(later_processed), request=request(), actor_ref="test-operator",
                    recorded_at_utc="2026-12-05T00:00:08Z",
                )
            self.assertEqual(store.phase3.count, 0)



if __name__ == "__main__":
    unittest.main()
