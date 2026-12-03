"""Tests for fail-closed governance and Intelligence League contracts."""
import unittest

from mgx.governance import (
    Action, ApprovalEvidence, AuthorizationContext, authorize_action,
)
from mgx.intelligence import CRISIS_SCENARIOS, brier_score, validate_forecast_record


NOW = "2026-12-03T12:00:00Z"


def approval(action=Action.PAID_SUBSCRIPTION, **overrides):
    data = dict(
        approval_id="approval-test-001",
        action=action,
        approver_id="owner-test",
        issued_at_utc="2026-12-03T11:00:00Z",
        expires_at_utc="2026-12-03T13:00:00Z",
    )
    data.update(overrides)
    return ApprovalEvidence(**data)


def trusted_verifier(evidence):
    return evidence.approval_id == "approval-test-001" and evidence.approver_id == "owner-test"


class GovernanceTests(unittest.TestCase):
    def test_research_allowed_without_approval(self):
        self.assertTrue(authorize_action(Action.RESEARCH, AuthorizationContext()).allowed)

    def test_sensitive_action_denied_without_approval(self):
        result = authorize_action(Action.PAID_SUBSCRIPTION, AuthorizationContext(), now_utc=NOW)
        self.assertFalse(result.allowed)

    def test_sensitive_action_requires_trusted_verifier(self):
        result = authorize_action(
            Action.PAID_SUBSCRIPTION,
            AuthorizationContext(approval=approval()),
            now_utc=NOW,
        )
        self.assertFalse(result.allowed)
        self.assertIn("verifier", result.reason)

    def test_matching_verified_approval_allows_exact_action(self):
        result = authorize_action(
            Action.PAID_SUBSCRIPTION,
            AuthorizationContext(approval=approval()),
            now_utc=NOW,
            approval_verifier=trusted_verifier,
        )
        self.assertTrue(result.allowed)

    def test_approval_cannot_be_reused_for_another_action(self):
        result = authorize_action(
            Action.CHANGE_RISK_LIMIT,
            AuthorizationContext(approval=approval(Action.PAID_SUBSCRIPTION)),
            now_utc=NOW,
            approval_verifier=trusted_verifier,
        )
        self.assertFalse(result.allowed)
        self.assertIn("scope", result.reason)

    def test_expired_approval_denied(self):
        result = authorize_action(
            Action.PAID_SUBSCRIPTION,
            AuthorizationContext(approval=approval(expires_at_utc="2026-12-03T11:59:59Z")),
            now_utc=NOW,
            approval_verifier=trusted_verifier,
        )
        self.assertFalse(result.allowed)

    def test_future_approval_denied(self):
        result = authorize_action(
            Action.PAID_SUBSCRIPTION,
            AuthorizationContext(approval=approval(issued_at_utc="2026-12-03T12:01:00Z")),
            now_utc=NOW,
            approval_verifier=trusted_verifier,
        )
        self.assertFalse(result.allowed)

    def test_naive_approval_timestamp_denied(self):
        result = authorize_action(
            Action.PAID_SUBSCRIPTION,
            AuthorizationContext(approval=approval(issued_at_utc="2026-12-03T11:00:00")),
            now_utc=NOW,
            approval_verifier=trusted_verifier,
        )
        self.assertFalse(result.allowed)

    def test_verifier_exception_fails_closed(self):
        def broken_verifier(_):
            raise RuntimeError("verification service unavailable")
        result = authorize_action(
            Action.PAID_SUBSCRIPTION,
            AuthorizationContext(approval=approval()),
            now_utc=NOW,
            approval_verifier=broken_verifier,
        )
        self.assertFalse(result.allowed)

    def test_live_order_blocked_even_with_valid_approval(self):
        result = authorize_action(
            Action.LIVE_ORDER,
            AuthorizationContext(approval=approval(Action.LIVE_ORDER)),
            now_utc=NOW,
            approval_verifier=trusted_verifier,
        )
        self.assertFalse(result.allowed)

    def test_unknown_action_fails_closed(self):
        self.assertFalse(authorize_action("wire_funds", AuthorizationContext()).allowed)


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
