import unittest
from dataclasses import replace
from mgx.financial_advisory import (
    ADVISERS, AdviceStatus, REQUIRED_CLIENT_CONTEXT,
    assess_advice_readiness, validate_adviser_registry,
)

class FinancialAdvisoryTests(unittest.TestCase):
    def test_sixteen_advisers_and_unique_contracts(self):
        self.assertEqual(len(ADVISERS),16)
        self.assertEqual(validate_adviser_registry(),())

    def test_no_adviser_can_approve_or_execute(self):
        self.assertTrue(all(not a.may_approve and not a.may_execute for a in ADVISERS))

    def test_suitability_reviewer_is_independent(self):
        reviewer=[a for a in ADVISERS if a.adviser_id=="F14"]
        self.assertEqual(len(reviewer),1)
        self.assertEqual(reviewer[0].independence_group,"independent_review")

    def test_approval_permission_injection_is_rejected(self):
        altered=(replace(ADVISERS[0],may_approve=True),)+ADVISERS[1:]
        self.assertTrue(any("approval_or_execution_forbidden" in e for e in validate_adviser_registry(altered)))

    def test_missing_client_context_fails_closed(self):
        self.assertEqual(assess_advice_readiness({},evidence_complete=True,conflicts_cleared=True),
                         AdviceStatus.INSUFFICIENT_CLIENT_CONTEXT)

    def test_conflict_blocks_even_complete_evidence(self):
        profile={key:"provided" for key in REQUIRED_CLIENT_CONTEXT}
        self.assertEqual(assess_advice_readiness(profile,evidence_complete=True,conflicts_cleared=False),
                         AdviceStatus.BLOCKED_CONFLICT_OR_RISK)

    def test_evidence_gap_remains_research_only(self):
        profile={key:"provided" for key in REQUIRED_CLIENT_CONTEXT}
        self.assertEqual(assess_advice_readiness(profile,evidence_complete=False,conflicts_cleared=True),
                         AdviceStatus.RESEARCH_ONLY)

    def test_human_decision_is_last_gate(self):
        profile={key:"provided" for key in REQUIRED_CLIENT_CONTEXT}
        self.assertEqual(assess_advice_readiness(profile,evidence_complete=True,conflicts_cleared=True,independent_review_passed=True),
                         AdviceStatus.HUMAN_DECISION_REQUIRED)

if __name__=="__main__": unittest.main()
