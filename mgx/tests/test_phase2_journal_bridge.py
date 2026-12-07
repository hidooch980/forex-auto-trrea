import tempfile
import unittest
from pathlib import Path

from mgx.phase2_journal_bridge import record_phase2_result
from mgx.phase2_services import (
    AssetLifecycleEvent, LiquidityCostEstimate, ModelCard, ModelStatus,
    PortfolioExposureSummary, ResearchArtifact, ScenarioResult,
)
from mgx.phase3_runtime import Phase3Journal, Phase3StoreError


class Phase2JournalBridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.journal = Phase3Journal.create_new(Path(self.temp.name) / "bridge.sqlite3")
        self.base = {
            "event_id": "bridge-event",
            "subject_id": "EURUSD:H1",
            "actor_ref": "local-test-attribution",
            "recorded_at_utc": "2026-12-04T10:00:00Z",
            "idempotency_key": "bridge-idem",
        }

    def tearDown(self):
        self.temp.cleanup()

    def record(self, service, result, **overrides):
        args = dict(self.base)
        args.update(overrides)
        return record_phase2_result(
            self.journal, service=service, result=result, **args
        )

    def test_all_six_phase2_result_families_persist_as_typed_events(self):
        results = [
            ("asset_lifecycle", AssetLifecycleEvent(
                1, "asset-evt", "EURUSD", "DRAFT", "UNDER_REVIEW",
                "2026-12-04T09:00:00Z", "evidence review", "0" * 64, "a" * 64,
            ), "asset_transition"),
            ("portfolio_exposure", PortfolioExposureSummary(
                2000.0, 1000.0, 1000.0, 100.0,
                (("forex", 100.0),), ("gross exposures remain separate",),
            ), "portfolio_snapshot"),
            ("stress_testing", ScenarioResult(
                "rate-shock", (("EURUSD", -25.0),), -25.0, 0.25,
                "EURUSD", "LOSS", ("deterministic only",),
            ), "stress_test"),
            ("execution_cost", LiquidityCostEstimate(
                2.0, 1.0, 0.5, 0.2, 0.1, 1.8, 18.0,
                "ESTIMATE_ONLY", ("offline estimate",),
            ), "execution_cost_estimate"),
            ("model_risk", ModelCard(
                "model-a", "1.0", "b" * 64, ("dataset-a",),
                100, True, True, True, False, 0.05, 10.0,
                ModelStatus.VALIDATION,
            ), "model_risk_transition"),
            ("research_library", ResearchArtifact(
                "artifact-a", "EURUSD structure", "2026-12-04T09:00:00Z",
                ("source-a",), ("claim-a",), ("limitation-a",), "c" * 64,
            ), "research_artifact"),
        ]
        for index, (service, result, expected_type) in enumerate(results):
            event = self.record(
                service, result,
                event_id=f"bridge-{index}",
                idempotency_key=f"bridge-idem-{index}",
            )
            self.assertEqual(event.event_type, expected_type)
            self.assertEqual(event.payload["service"], service)
            self.assertIsInstance(event.payload["service_result"], dict)
        self.assertEqual(self.journal.count, 6)
        self.assertTrue(self.journal.verify())

    def test_enum_and_tuple_values_are_json_normalized(self):
        result = ModelCard(
            "model-b", "1.0", "d" * 64, ("dataset-a", "dataset-b"),
            100, True, True, True, False, 0.05, 10.0, ModelStatus.RESEARCH,
        )
        event = self.record("model_risk", result)
        self.assertEqual(event.payload["service_result"]["status"], "RESEARCH")
        self.assertEqual(event.payload["service_result"]["dataset_ids"],
                         ["dataset-a", "dataset-b"])

    def test_duplicate_identical_result_is_idempotent(self):
        result = ScenarioResult(
            "shock", (("BTC", -10.0),), -10.0, 1.0,
            "BTC", "LOSS", ("deterministic",),
        )
        first = self.record("stress_testing", result)
        second = self.record("stress_testing", result)
        self.assertEqual(first, second)
        self.assertEqual(self.journal.count, 1)

    def test_unknown_service_and_non_dataclass_result_fail_closed(self):
        result = ScenarioResult("shock", (("BTC", -1.0),), -1.0, 0.1,
                                "BTC", "LOSS", ("deterministic",))
        with self.assertRaises(Phase3StoreError):
            self.record("live_execution", result)
        with self.assertRaises(Phase3StoreError):
            self.record("stress_testing", {"pnl": -1})

    def test_non_finite_service_output_is_rejected(self):
        result = LiquidityCostEstimate(
            2.0, float("nan"), 0.5, 0.2, 0.1, 1.8, 18.0,
            "ESTIMATE_ONLY", ("invalid fixture",),
        )
        with self.assertRaises(Phase3StoreError):
            self.record("execution_cost", result)
        self.assertEqual(self.journal.count, 0)


if __name__ == "__main__":
    unittest.main()
