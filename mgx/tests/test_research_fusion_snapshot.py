from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from mgx.gfimac import (
    CostClass, DataRecord, DataStatus, FreshnessPolicy, SourceContract,
    SourceStatus, fuse_evidence,
)
from mgx.source_health import ObservationOutcome, PersistentSourceRegistry


class PersistentSnapshotFusionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = PersistentSourceRegistry.create_new(
            Path(self.temp.name) / "sources.sqlite3"
        )
        source = SourceContract(
            source_id="feed-a", provider_name="Example Data",
            source_type="market_data", official_url="https://example.test/data",
            data_categories=("spot_quote",), terms_reference="https://example.test/terms",
            cost_class=CostClass.FREE, rate_limit_reference="published quota",
            coverage=("EURUSD",), auth_method="none", update_cadence_seconds=10,
            status=SourceStatus.REVIEWED, reviewed_at_utc="2026-12-07T10:00:00Z",
        )
        self.store.register(
            source, event_id="register-a", actor_ref="test",
            recorded_at_utc="2026-12-07T10:00:00Z", idempotency_key="register-a",
        )
        self.record = DataRecord(
            record_id="quote-1", source_id="feed-a", source_version="v1",
            symbol="EURUSD", asset_class="FX", category="spot_quote",
            event_time_utc="2026-12-07T10:00:01Z",
            receive_time_utc="2026-12-07T10:00:02Z",
            processing_time_utc="2026-12-07T10:00:03Z",
            timezone_name="UTC", value=1.1, unit="price",
            quality_status=DataStatus.VALID, confidence_metadata={"method": "direct"},
            version="1", market_scope="BROKER_A_SPOT", rights_basis="public_terms",
        )
        self.policy = {"spot_quote": FreshnessPolicy("spot_quote", 30)}
        self.as_of = "2026-12-07T10:00:10Z"

    def tearDown(self):
        self.temp.cleanup()

    def fuse_snapshot(self):
        registry, health, revisions = self.store.gfimac_snapshot_details(as_of_utc=self.as_of)
        result = fuse_evidence(
            [self.record], policies=self.policy, as_of_utc=self.as_of,
            source_registry=registry, source_health_by_id=health,
        )
        return result, health, revisions

    def observe(self, outcome=ObservationOutcome.SUCCESS, observed="2026-12-07T10:00:04Z"):
        self.store.observe(
            source_id="feed-a", outcome=outcome, observed_at_utc=observed,
            latency_ms=100, event_id="health-a", actor_ref="test",
            recorded_at_utc="2026-12-07T10:00:05Z", idempotency_key="health-a",
        )

    def test_persistent_snapshot_without_observation_fails_closed(self):
        result, health, revisions = self.fuse_snapshot()
        self.assertEqual(health, {"feed-a": "NO_OBSERVATION"})
        self.assertEqual(revisions, {"feed-a": 1})
        self.assertEqual(result.status, "INSUFFICIENT_DATA")
        self.assertEqual(result.rejected_record_ids, ("quote-1",))

    def test_successful_reported_health_permits_valid_evidence(self):
        self.observe()
        result, health, revisions = self.fuse_snapshot()
        self.assertEqual(health, {"feed-a": "RECENT_SUCCESS_REPORTED"})
        self.assertEqual(revisions, {"feed-a": 1})
        self.assertEqual(result.status, "VALID")
        self.assertEqual(result.accepted_record_ids, ("quote-1",))

    def test_failed_health_observation_blocks_evidence(self):
        self.observe(outcome=ObservationOutcome.FAILURE)
        result, health, _ = self.fuse_snapshot()
        self.assertEqual(health, {"feed-a": "FAILURE_REPORTED"})
        self.assertEqual(result.accepted_record_ids, ())
        self.assertEqual(result.rejected_record_ids, ("quote-1",))

    def test_future_observation_blocks_evidence(self):
        self.observe(observed="2026-12-07T10:00:11Z")
        result, health, _ = self.fuse_snapshot()
        self.assertEqual(health, {"feed-a": "INVALID_FUTURE_OBSERVATION"})
        self.assertEqual(result.accepted_record_ids, ())

    def test_historical_snapshot_does_not_use_later_recorded_health(self):
        self.observe()
        historical_registry, historical_health, _ = self.store.gfimac_snapshot_details(
            as_of_utc="2026-12-07T10:00:04Z",
        )
        result = fuse_evidence(
            [self.record], policies=self.policy, as_of_utc=self.as_of,
            source_registry=historical_registry,
            source_health_by_id=historical_health,
        )
        self.assertEqual(historical_health, {"feed-a": "NO_OBSERVATION"})
        self.assertEqual(result.accepted_record_ids, ())


if __name__ == "__main__":
    unittest.main()
