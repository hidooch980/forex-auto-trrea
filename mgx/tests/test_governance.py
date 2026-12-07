from __future__ import annotations

import unittest

from mgx.governance import (
    Action, ApprovalEvidence, AuthorizationContext, authorize_action,
)


NOW = "2026-12-07T10:00:00Z"


def approval(action=Action.EXTERNAL_PUBLICATION, **changes):
    values = {
        "approval_id": "approval-1",
        "action": action,
        "approver_id": "human-owner",
        "issued_at_utc": "2026-12-07T09:00:00Z",
        "expires_at_utc": "2026-12-07T11:00:00Z",
    }
    values.update(changes)
    return ApprovalEvidence(**values)


class GovernanceAuthorizationTests(unittest.TestCase):
    def test_research_and_internal_report_are_limited_to_research_scope(self):
        for action in (Action.RESEARCH, Action.INTERNAL_REPORT):
            with self.subTest(action=action):
                result = authorize_action(action, AuthorizationContext())
                self.assertTrue(result.allowed)
                self.assertIn("research-only", result.reason)

    def test_sensitive_action_requires_action_scoped_approval(self):
        for action in (
            Action.EXTERNAL_PUBLICATION, Action.PAID_SUBSCRIPTION,
            Action.SENSITIVE_ACCOUNT_CONNECT, Action.CHANGE_RISK_LIMIT,
        ):
            with self.subTest(action=action):
                result = authorize_action(action, AuthorizationContext(), now_utc=NOW)
                self.assertFalse(result.allowed)
                self.assertIn("approval", result.reason)

    def test_valid_verified_approval_allows_only_its_exact_action(self):
        evidence = approval()
        result = authorize_action(
            Action.EXTERNAL_PUBLICATION, AuthorizationContext(evidence),
            now_utc=NOW, approval_verifier=lambda item: item is evidence,
        )
        self.assertTrue(result.allowed)
        self.assertEqual(result.reason, "verified, scoped human approval")
        mismatch = authorize_action(
            Action.PAID_SUBSCRIPTION, AuthorizationContext(evidence),
            now_utc=NOW, approval_verifier=lambda item: True,
        )
        self.assertFalse(mismatch.allowed)
        self.assertIn("scope", mismatch.reason)

    def test_missing_verifier_and_false_verifier_fail_closed(self):
        evidence = approval()
        missing = authorize_action(
            evidence.action, AuthorizationContext(evidence), now_utc=NOW,
        )
        rejected = authorize_action(
            evidence.action, AuthorizationContext(evidence), now_utc=NOW,
            approval_verifier=lambda item: False,
        )
        self.assertFalse(missing.allowed)
        self.assertFalse(rejected.allowed)

    def test_verifier_exception_fails_closed(self):
        def broken(_):
            raise RuntimeError("verification service unavailable")
        result = authorize_action(
            Action.EXTERNAL_PUBLICATION, AuthorizationContext(approval()),
            now_utc=NOW, approval_verifier=broken,
        )
        self.assertFalse(result.allowed)
        self.assertIn("could not be verified", result.reason)

    def test_expired_future_and_naive_approval_timestamps_are_rejected(self):
        cases = (
            approval(expires_at_utc="2026-12-07T09:59:59Z"),
            approval(issued_at_utc="2026-12-07T10:00:01Z"),
            approval(issued_at_utc="2026-12-07T09:00:00"),
        )
        for evidence in cases:
            with self.subTest(evidence=evidence):
                result = authorize_action(
                    Action.EXTERNAL_PUBLICATION, AuthorizationContext(evidence),
                    now_utc=NOW, approval_verifier=lambda item: True,
                )
                self.assertFalse(result.allowed)

    def test_live_orders_are_unconditionally_denied(self):
        evidence = approval(action=Action.LIVE_ORDER)
        result = authorize_action(
            Action.LIVE_ORDER, AuthorizationContext(evidence), now_utc=NOW,
            approval_verifier=lambda item: True,
        )
        self.assertFalse(result.allowed)
        self.assertIn("disabled", result.reason)

    def test_invalid_action_or_context_fails_closed(self):
        self.assertFalse(authorize_action("live_order", AuthorizationContext()).allowed)
        self.assertFalse(authorize_action(Action.RESEARCH, object()).allowed)


if __name__ == "__main__":
    unittest.main()
