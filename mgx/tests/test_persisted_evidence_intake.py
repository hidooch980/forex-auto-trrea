from types import SimpleNamespace
import unittest

from mgx.gfimac import DataRecord, DataStatus, FreshnessPolicy, FusionResult, SourceStatus
from mgx.persisted_evidence_intake import (
    PersistedEvidenceError,
    build_persisted_evidence_snapshot,
)


AS_OF = "2026-12-05T10:00:00Z"


def record(record_id="r1", *, symbol="EURUSD", category="price", source_id="src1"):
    return DataRecord(
        record_id=record_id,
        source_id=source_id,
        source_version="v1",
        symbol=symbol,
        asset_class="FX",
        category=category,
        event_time_utc="2026-12-05T09:59:00Z",
        receive_time_utc="2026-12-05T09:59:01Z",
        processing_time_utc="2026-12-05T09:59:02Z",
        timezone_name="UTC",
        value=1.08,
        unit="quote",
        quality_status=DataStatus.VALID,
        confidence_metadata={},
        version="1",
        market_scope="SPOT",
        rights_basis="LICENSED",
    )


class FakeStore:
    def __init__(self, records, *, health="RECENT_SUCCESS_REPORTED", fusion=None):
        self.records = tuple(records)
        self.health = health
        self.fusion = fusion
        self.fused_records = None

    def gfimac_snapshot_details(self, *, as_of_utc):
        registry = SimpleNamespace(get=lambda source_id: SimpleNamespace(status=SourceStatus.REVIEWED))
        return registry, {"src1": self.health}, {"src1": 1}

    def load_provider_records(self, *, as_of_utc):
        return self.records

    def fuse_evidence(
        self, records, *, policies, as_of_utc,
        conflict_tolerance=None, time_tolerance_seconds=None,
    ):
        self.fused_records = tuple(records)
        return self.fusion or FusionResult(
            accepted_record_ids=tuple(row.record_id for row in self.fused_records),
            warning_record_ids=(),
            rejected_record_ids=(),
            conflicts=(),
            status="VALID",
            evidence_hash="a" * 64,
        )


class PersistedEvidenceIntakeTests(unittest.TestCase):
    def setUp(self):
        self.policies = {"price": FreshnessPolicy("price", 300)}

    def build(self, store, **overrides):
        args = {
            "symbol": "EURUSD",
            "asset_class": "FX",
            "market_scope": "SPOT",
            "categories": ("price",),
            "policies": self.policies,
            "as_of_utc": AS_OF,
        }
        args.update(overrides)
        return build_persisted_evidence_snapshot(store, **args)

    def test_only_exact_market_scope_records_are_fused(self):
        wanted = record()
        other_symbol = record("r2", symbol="GBPUSD")
        store = FakeStore((wanted, other_symbol))
        report = self.build(store)
        self.assertEqual(report.disposition, "READY_FOR_ANALYST_ASSEMBLY")
        self.assertEqual(report.record_ids, ("r1",))
        self.assertEqual(tuple(row.record_id for row in store.fused_records), ("r1",))
        self.assertFalse(report.execution_allowed)
        self.assertTrue(report.human_review_required)

    def test_missing_records_fail_closed(self):
        report = self.build(FakeStore(()))
        self.assertEqual(report.disposition, "INSUFFICIENT_DATA")
        self.assertIsNone(report.fusion)

    def test_unhealthy_source_blocks_before_fusion(self):
        store = FakeStore((record(),), health="OBSERVATION_STALE")
        report = self.build(store)
        self.assertEqual(report.disposition, "BLOCKED")
        self.assertIsNone(store.fused_records)

    def test_fusion_conflict_requires_review(self):
        conflict = SimpleNamespace(disposition="CONFLICTED")
        fusion = FusionResult(("r1",), (), (), (conflict,), "CONFLICTED", "b" * 64)
        report = self.build(FakeStore((record(),), fusion=fusion))
        self.assertEqual(report.disposition, "WAIT_REVIEW_REQUIRED")

    def test_quality_warning_requires_review(self):
        fusion = FusionResult((), ("r1",), (), (), "VALID_WITH_WARNING", "c" * 64)
        report = self.build(FakeStore((record(),), fusion=fusion))
        self.assertEqual(report.disposition, "WAIT_REVIEW_REQUIRED")

    def test_missing_freshness_policy_is_rejected(self):
        with self.assertRaises(PersistedEvidenceError):
            self.build(FakeStore((record(),)), policies={})

    def test_unspecified_market_scope_is_rejected(self):
        with self.assertRaises(PersistedEvidenceError):
            self.build(FakeStore((record(),)), market_scope="UNSPECIFIED")


if __name__ == "__main__":
    unittest.main()
