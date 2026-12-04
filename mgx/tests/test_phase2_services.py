import unittest

from mgx.phase2_services import (
    AssetLifecycleRecord, AssetLifecycleRegistry, AssetStatus, Exposure,
    LiquidityCostInput, ModelCard, ModelRiskRegistry, ModelStatus,
    ResearchLibrary, ScenarioShock, aggregate_exposures,
    estimate_execution_cost, run_scenario,
)


class AssetLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.registry = AssetLifecycleRegistry()
        self.registry.propose(AssetLifecycleRecord(
            "fx:eurusd:venue-a", "EURUSD", "forex", "VENUE_A",
            ("src:contract", "src:legal"), "2026-12-04T00:00:00Z"))

    def test_activation_requires_three_independent_gates(self):
        self.registry.transition(asset_id="fx:eurusd:venue-a", event_id="e1",
            target=AssetStatus.UNDER_REVIEW, occurred_at_utc="2026-12-04T01:00:00Z",
            reason="review started")
        with self.assertRaises(ValueError):
            self.registry.transition(asset_id="fx:eurusd:venue-a", event_id="e2",
                target=AssetStatus.ACTIVE, occurred_at_utc="2026-12-04T02:00:00Z",
                reason="not enough evidence", legal_review_passed=True)
        event = self.registry.transition(asset_id="fx:eurusd:venue-a", event_id="e3",
            target=AssetStatus.ACTIVE, occurred_at_utc="2026-12-04T03:00:00Z",
            reason="all gates passed", legal_review_passed=True,
            data_rights_verified=True, instrument_identity_verified=True)
        self.assertEqual(event.to_status, "ACTIVE")
        self.assertTrue(self.registry.verify_chain())

    def test_quarantine_and_retirement_are_one_way_safe_states(self):
        self.registry.transition(asset_id="fx:eurusd:venue-a", event_id="q1",
            target=AssetStatus.QUARANTINED, occurred_at_utc="2026-12-04T01:00:00Z",
            reason="unverified metadata")
        self.registry.transition(asset_id="fx:eurusd:venue-a", event_id="r1",
            target=AssetStatus.RETIRED, occurred_at_utc="2026-12-04T02:00:00Z",
            reason="instrument discontinued")
        with self.assertRaises(ValueError):
            self.registry.transition(asset_id="fx:eurusd:venue-a", event_id="r2",
                target=AssetStatus.UNDER_REVIEW, occurred_at_utc="2026-12-04T03:00:00Z",
                reason="cannot resurrect")
        self.assertTrue(self.registry.verify_chain())

    def test_duplicate_ids_and_non_utc_timestamps_rejected(self):
        with self.assertRaises(ValueError):
            self.registry.propose(AssetLifecycleRecord(
                "fx:eurusd:venue-a", "EURUSD", "forex", "VENUE_A",
                ("src",), "2026-12-04T00:00:00Z"))
        with self.assertRaises(ValueError):
            self.registry.transition(asset_id="fx:eurusd:venue-a", event_id="bad",
                target=AssetStatus.QUARANTINED, occurred_at_utc="2026-12-04T03:00:00+03:00",
                reason="bad timestamp")


class PortfolioAndScenarioTests(unittest.TestCase):
    def test_gross_risk_never_nets_hedged_exposure(self):
        result = aggregate_exposures([
            Exposure("a", "fx", "long", 10000, 100),
            Exposure("b", "fx", "short", 9000, 90),
        ])
        self.assertEqual(result.gross_notional, 19000)
        self.assertEqual(result.gross_stop_risk, 190)

    def test_repeated_asset_positions_aggregate_without_netting_risk(self):
        result = aggregate_exposures([Exposure("a", "fx", "long", 100, 1),
                                      Exposure("a", "fx", "long", 50, 2),
                                      Exposure("b", "fx", "short", 75, 3)])
        self.assertEqual(result.gross_notional, 225)
        self.assertEqual(result.gross_long, 150)
        self.assertEqual(result.gross_short, 75)
        self.assertEqual(result.gross_stop_risk, 6)
        with self.assertRaises(ValueError):
            aggregate_exposures([Exposure("bad", "fx", "long", -1, 1)])

    def test_explicit_scenario_shocks_are_deterministic(self):
        exposures = [Exposure("gold", "metals", "long", 10000, 200),
                     Exposure("eurusd", "fx", "short", 5000, 100)]
        result = run_scenario(exposures, ScenarioShock(
            "risk-off", {"metals": -5.0, "fx": 2.0},
            "2026-12-04T00:00:00Z", "illustrative shock"), equity=20000)
        self.assertEqual(result.total_pnl, -600)
        self.assertEqual(result.classification, "LOSS")
        self.assertEqual(result.loss_pct_of_equity, 3.0)


class LiquidityAndModelTests(unittest.TestCase):
    def test_cost_estimate_includes_all_components_and_flags_participation(self):
        result = estimate_execution_cost(LiquidityCostInput(
            10000, 50000, 2, 1, 3, 10, 5))
        self.assertAlmostEqual(result.total_cost_bps, 6.4)
        self.assertAlmostEqual(result.total_cost, 6.4)
        self.assertEqual(result.status, "REVIEW_REQUIRED")
        self.assertTrue(any("participation exceeds" in warning for warning in result.warnings))

    def test_model_cannot_reach_live_and_requires_validation_gates(self):
        registry = ModelRiskRegistry(min_sample=50, max_calibration_error=0.1,
                                     max_drawdown_pct=20)
        card = ModelCard("model-a", "1.0", "a" * 64, ("dataset:1",),
                         60, True, True, True, True, 0.05, 10)
        registry.register(card)
        self.assertEqual(registry.promote_to_validation("model-a", "1.0").status,
                         ModelStatus.VALIDATION)
        self.assertEqual(registry.approve_shadow_only("model-a", "1.0").status,
                         ModelStatus.SHADOW_ONLY)
        self.assertFalse(hasattr(ModelStatus, "LIVE"))

    def test_model_missing_independent_review_is_blocked(self):
        registry = ModelRiskRegistry(min_sample=2)
        registry.register(ModelCard("m", "1", "b" * 64, ("d",), 2, True, True,
                                     True, False, 0.01, 1))
        registry.promote_to_validation("m", "1")
        with self.assertRaises(ValueError):
            registry.approve_shadow_only("m", "1")


class ResearchLibraryTests(unittest.TestCase):
    def test_provenance_and_limitations_are_mandatory(self):
        library = ResearchLibrary()
        item = library.publish(artifact_id="r1", topic="macro scenario",
            as_of_utc="2026-12-04T00:00:00Z", source_ids=("central-bank-release",),
            claims=("source reports policy unchanged",),
            limitations=("not a forecast",))
        self.assertEqual(len(item.content_hash), 64)
        with self.assertRaises(ValueError):
            library.publish(artifact_id="r1", topic="overwrite",
                as_of_utc="2026-12-04T00:00:00Z", source_ids=("s",),
                claims=("c",), limitations=("l",))
        with self.assertRaises(ValueError):
            library.publish(artifact_id="r2", topic="missing caveat",
                as_of_utc="2026-12-04T00:00:00Z", source_ids=("s",),
                claims=("c",), limitations=())


if __name__ == "__main__":
    unittest.main()
