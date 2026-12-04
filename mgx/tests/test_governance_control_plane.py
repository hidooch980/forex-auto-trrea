import unittest

from mgx.governance_control_plane import (
    CAPABILITIES, GovernanceAction, GovernanceRole, WorkflowAssignment,
    WorkflowStatus, assess_workflow, authorize_action, validate_assignment,
    validate_control_plane, validate_governance_integration,
)


class GovernanceControlPlaneTests(unittest.TestCase):
    def test_registry_is_complete_and_unique(self):
        self.assertEqual(validate_control_plane(), ())
        self.assertEqual(validate_governance_integration(), ())
        self.assertEqual(len(CAPABILITIES), 14)

    def test_live_and_sensitive_actions_fail_closed_for_every_role(self):
        for role in GovernanceRole:
            for action in (GovernanceAction.LIVE_ORDER, GovernanceAction.APPROVE_SENSITIVE,
                           GovernanceAction.CHANGE_RISK_LIMITS, GovernanceAction.CONNECT_ACCOUNT,
                           GovernanceAction.ENABLE_PAID_SERVICE, GovernanceAction.PUBLIC_PUBLISH,
                           GovernanceAction.MOVE_FUNDS):
                self.assertFalse(authorize_action(role, action).allowed)

    def test_ai_can_propose_research_but_cannot_review_veto_or_approve(self):
        self.assertTrue(authorize_action(GovernanceRole.AI_ASSISTANT, GovernanceAction.PROPOSE_RESEARCH).allowed)
        for action in (GovernanceAction.REVIEW_RESEARCH, GovernanceAction.VETO_OR_SUSPEND,
                       GovernanceAction.APPROVE_SENSITIVE, GovernanceAction.LIVE_ORDER):
            self.assertFalse(authorize_action(GovernanceRole.AI_ASSISTANT, action).allowed)

    def test_arian_coordinates_but_cannot_veto(self):
        self.assertTrue(authorize_action(GovernanceRole.ARIAN_PRIME, GovernanceAction.COORDINATE_WORK).allowed)
        self.assertFalse(authorize_action(GovernanceRole.ARIAN_PRIME, GovernanceAction.VETO_OR_SUSPEND).allowed)

    def test_risk_audit_has_veto(self):
        self.assertTrue(authorize_action(GovernanceRole.RISK_AUDIT, GovernanceAction.VETO_OR_SUSPEND).allowed)

    def test_workflow_requires_all_gates_and_only_reaches_human_review(self):
        result = assess_workflow(evidence_complete=True, data_quality_pass=True, independent_review_complete=True)
        self.assertEqual(result.status, WorkflowStatus.READY_FOR_HUMAN_REVIEW)
        self.assertIn("no_execution", result.reason)

    def test_veto_has_priority_over_positive_gates(self):
        result = assess_workflow(evidence_complete=True, data_quality_pass=True,
                                 independent_review_complete=True, risk_veto=True)
        self.assertEqual(result.status, WorkflowStatus.VETOED)

    def test_missing_quality_or_evidence_blocks(self):
        result = assess_workflow(evidence_complete=True, data_quality_pass=False,
                                 independent_review_complete=True)
        self.assertEqual(result.status, WorkflowStatus.INSUFFICIENT_EVIDENCE)

    def test_conflict_and_missing_independent_review_block(self):
        conflict = assess_workflow(evidence_complete=True, data_quality_pass=True,
                                   independent_review_complete=True, unresolved_conflict=True)
        review = assess_workflow(evidence_complete=True, data_quality_pass=True,
                                 independent_review_complete=False)
        self.assertEqual(conflict.status, WorkflowStatus.BLOCKED)
        self.assertEqual(review.status, WorkflowStatus.BLOCKED)

    def test_assignment_separates_all_actors_and_veto_identity(self):
        valid = WorkflowAssignment("wf-1", "p", "r", "a", "e", "v")
        self.assertEqual(validate_assignment(valid), ())
        invalid = WorkflowAssignment("wf-2", "same", "same", "a", "e", "e")
        errors = validate_assignment(invalid)
        self.assertIn("proposer_reviewer_approver_executor_must_be_distinct", errors)
        self.assertIn("risk_veto_identity_must_be_independent", errors)


if __name__ == "__main__":
    unittest.main()
