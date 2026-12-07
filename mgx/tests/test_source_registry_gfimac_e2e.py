"""End-to-end tests for persistent source health snapshots feeding GFIMAC."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from mgx.gfimac import (
    CostClass, DataRecord, DataStatus, FreshnessPolicy, SourceContract,
    SourceRegistry, SourceStatus, fuse_evidence,
)
from mgx.source_health import (
    ObservationOutcome, PersistentSourceRegistry,
)


AS_OF = "2026-12-07T10:00:00Z"


def source(source_id: str = "feed-a", *, status: SourceStatus = SourceStatus.REVIEWED):
    return SourceContract(
        source_id=source_id,
        provider_name="Example Provider",
        source_type="market_data",
        official_url="https://example.test/market",
        data_categories=("spot_quote",),
        terms_reference="https://example.test/terms",
        cost_class=CostClass.FREE,
        rate_limit_reference="published quota",
        coverage=("EURUSD",),
        auth_method="none",
        update_cadence_seconds=10,
        status=status,
        reviewed_at_utc="2026-12-06T00:00:00Z" if status is SourceStatus.REVIEWED else None,
    )


def record(record_id: str = "quote-a", source_id: str = "feed-a", value: float = 1.1):
    return DataRecord(
        record_id=record_id,
        source_id=source_id,
        source_version="v1",
        symbol="EURUSD",
        asset_class="FX",
        category="spot_quote",
        event_time_utc="2026-12-07T09:59:58Z",
        receive_time_utc="2026-12-07T09:59:59Z",
        processing_time_utc=AS_OF,
        timezone_name="UTC",
        value=value,
        unit="price",
        quality_status=DataStatus.VALID,
        confidence_metadata={"method": "direct"},
        version="1",
        market_scope="BROKER_A_SPOT",
        rights_basis="public_terms",
    )


class SourceRegistryGfimacEndToEndTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = PersistentSourceRegistry.create_new(
            Path(self.temp.name) / "sources.sqlite3"
        )
        self.policy = {"spot_quote": FreshnessPolicy("spot_quote", 10)}

    def tearDown(self):
        self.temp.cleanup()

    def register(self, src=None, *, source_id="feed-a"):
        return self.store.register(
            src or source(source_id),
            event_id=f"register-{source_id}",
            actor_ref="test-operator",
            recorded_at_utc="2026-12-07T09:59:40Z",
            idempotency_key=f"register-{source_id}",
        )

    def observe(self, *, source_id="feed-a", outcome=ObservationOutcome.SUCCESS,
                observed_at="2026-12-07T09:59:59Z",
                recorded_at="2026-12-07T09:59:59Z"):
        self.store.observe(
            source_id=source_id,
            outcome=outcome,
            observed_at_utc=observed_at,
            latency_ms=125 if outcome is ObservationOutcome.SUCCESS else None,
            error_code=None if outcome is ObservationOutcome.SUCCESS else "provider_timeout",
            event_id=f"health-{source_id}",
            actor_ref="test-operator",
            recorded_at_utc=recorded_at,
            idempotency_key=f"health-{source_id}",
        )

    def fuse(self, row, registry, health):
        return fuse_evidence(
            [row],
            policies=self.policy,
            as_of_utc=AS_OF,
            source_registry=registry,
            source_health_by_id=health,
        )

    def test_persistent_success_snapshot_allows_fresh_record(self):
        self.register()
        self.observe()
        registry, health, revisions = self.store.gfimac_snapshot_details(as_of_utc=AS_OF)
        result = self.fuse(record(), registry, health)
        self.assertEqual(revisions, {"feed-a": 1})
        self.assertEqual(health, {"feed-a": "RECENT_SUCCESS_REPORTED"})
        self.assertEqual(result.status, "VALID")
        self.assertEqual(result.accepted_record_ids, ("quote-a",))
        self.assertEqual(result.rejected_record_ids, ())

    def test_persistent_failure_snapshot_blocks_record(self):
        self.register()
        self.observe(outcome=ObservationOutcome.FAILURE)
        registry, health, _ = self.store.gfimac_snapshot_details(as_of_utc=AS_OF)
        result = self.fuse(record(), registry, health)
        self.assertNotEqual(health["feed-a"], "RECENT_SUCCESS_REPORTED")
        self.assertEqual(result.accepted_record_ids, ())
        self.assertEqual(result.rejected_record_ids, ("quote-a",))

    def test_stale_success_snapshot_blocks_record(self):
        self.register()
        self.observe(observed_at="2026-12-07T09:58:00Z")
        registry, health, _ = self.store.gfimac_snapshot_details(as_of_utc=AS_OF)
        result = self.fuse(record(), registry, health)
        self.assertEqual(health["feed-a"], "OBSERVATION_STALE")
        self.assertEqual(result.accepted_record_ids, ())

    def test_unreviewed_source_blocks_even_when_success_was_reported(self):
        self.register(source(status=SourceStatus.REGISTERED_UNVERIFIED))
        self.observe()
        registry, health, _ = self.store.gfimac_snapshot_details(as_of_utc=AS_OF)
        result = self.fuse(record(), registry, health)
        self.assertEqual(health["feed-a"], "SOURCE_UNREVIEWED")
        self.assertEqual(result.accepted_record_ids, ())

    def test_future_recorded_health_observation_is_not_used_for_historical_fusion(self):
        self.register()
        self.observe(recorded_at="2026-12-07T10:00:01Z")
        registry, health, _ = self.store.gfimac_snapshot_details(as_of_utc=AS_OF)
        result = self.fuse(record(), registry, health)
        self.assertEqual(health["feed-a"], "NO_OBSERVATION")
        self.assertEqual(result.accepted_record_ids, ())

    def test_missing_source_health_snapshot_fails_closed(self):
        registry = SourceRegistry([source()])
        result = self.fuse(record(), registry, {})
        self.assertEqual(result.accepted_record_ids, ())
        self.assertEqual(result.rejected_record_ids, ("quote-a",))


if __name__ == "__main__":
    unittest.main()
