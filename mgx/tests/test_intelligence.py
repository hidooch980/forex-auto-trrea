"""Tests for research-only governance and Intelligence League contracts."""
import unittest

from mgx.governance import Action, AuthorizationContext, authorize_action
from mgx.intelligence import CRISIS_SCENARIOS, brier_score, validate_forecast_record


class GovernanceTests(unittest.TestCase):
    def test_research_allowed_without_approval(self):
        self.assertTrue(authorize_action(Action.RESEARCH, AuthorizationContext()).allowed)

    def test_paid_subscription_requires_approval(self):
        result = authorize_action(Action.PAID_SUBSCRIPTION, AuthorizationContext())
        self.assertFalse(result.allowed)

    def test_live_order_blocked_even_if_approved(self):
        result = authorize_action(
            Action.LIVE_ORDER,
            AuthorizationContext(human_approved=True, live_execution_enabled=False),
        )
        self.assertFalse(result.allowed)

    def test_live_order_not_implemented_even_if_flagged(self):
        result = authorize_action(
            Action.LIVE_ORDER,
            AuthorizationContext(human_approved=True, live_execution_enabled=True),
        )
        self.assertFalse(result.allowed)
        self.assertIn("not implemented", result.reason)

    def test_unknown_action_fails_closed(self):
        result = authorize_action("wire_funds", AuthorizationContext())
        self.assertFalse(result.allowed)


class IntelligenceTests(unittest.TestCase):
    def test_brier_score_perfect_forecast(self):
        self.assertEqual(brier_score(1.0, 1), 0.0)

    def test_brier_score_worst_forecast(self):
        self.assertEqual(brier_score(1.0, 0), 1.0)

    def test_brier_rejects_nan(self):
        with self.assertRaises(ValueError):
            brier_score(float("nan"), 1)

    def test_brier_rejects_boolean_outcome(self):
        with self.assertRaises(ValueError):
            brier_score(0.5, True)

    def test_forecast_requires_sources(self):
        record = dict(forecast_id="f1", asset_id="EURUSD",
                      model_version="v1", as_of_utc="2026-12-03T00:00:00Z",
                      horizon="1d", probability=0.6, source_ids=[])
        with self.assertRaises(ValueError):
            validate_forecast_record(record)

    def test_crisis_scenarios_are_unique(self):
        ids = [scenario.scenario_id for scenario in CRISIS_SCENARIOS]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertGreaterEqual(len(ids), 5)


if __name__ == "__main__":
    unittest.main()
