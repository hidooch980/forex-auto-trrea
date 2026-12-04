import unittest
from mgx.authority import Action, Role, authorize


class AuthorityPolicyTests(unittest.TestCase):
    def test_researcher_can_propose_but_not_approve(self):
        self.assertTrue(authorize(Role.RESEARCHER, Action.PROPOSE_DECISION).allowed)
        self.assertFalse(authorize(Role.RESEARCHER, Action.APPROVE_RESEARCH).allowed)

    def test_independent_reviewer_can_record_review(self):
        self.assertTrue(authorize(Role.INDEPENDENT_REVIEWER, Action.RECORD_REVIEW).allowed)
        self.assertFalse(authorize(Role.INDEPENDENT_REVIEWER, Action.PROPOSE_DECISION).allowed)

    def test_veto_officer_has_veto_and_suspend_not_owner_controls(self):
        self.assertTrue(authorize(Role.RISK_VETO_OFFICER, Action.VETO_RESEARCH).allowed)
        self.assertTrue(authorize(Role.RISK_VETO_OFFICER, Action.SUSPEND_COUNCIL).allowed)
        self.assertFalse(authorize(Role.RISK_VETO_OFFICER, Action.CHANGE_RISK_LIMITS).allowed)

    def test_owner_gated_actions_fail_closed_without_trusted_adapter(self):
        for action in (Action.PUBLIC_PUBLISH, Action.CONNECT_BROKER_ACCOUNT,
                       Action.CHANGE_RISK_LIMITS, Action.ENABLE_PAID_SERVICE,
                       Action.CHANGE_RESEARCH_POLICY):
            decision = authorize(Role.OWNER, action)
            self.assertFalse(decision.allowed)
            self.assertTrue(decision.requires_owner_approval)
            self.assertEqual(decision.reason, "trusted_identity_and_approval_adapter_not_integrated")

    def test_live_orders_always_denied(self):
        for role in Role:
            self.assertFalse(authorize(role, Action.LIVE_ORDER).allowed)

    def test_unknown_role_fails_closed(self):
        self.assertFalse(authorize("ADMIN", Action.READ_RESEARCH).allowed)


if __name__ == "__main__":
    unittest.main()
