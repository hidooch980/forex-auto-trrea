import unittest

from asi_core import (
    ActionClass,
    EvidenceLedger,
    SpecialistProposal,
    combine_proposals,
    evaluate_action,
)


class PolicyTests(unittest.TestCase):
    def test_analysis_is_allowed(self):
        decision = evaluate_action(ActionClass.ANALYSIS)
        self.assertTrue(decision.allowed)
        self.assertFalse(decision.requires_human_approval)

    def test_financial_execution_is_denied_even_with_approval_flag(self):
        decision = evaluate_action(ActionClass.FINANCIAL_EXECUTION, human_approved=True)
        self.assertFalse(decision.allowed)
        self.assertTrue(decision.requires_human_approval)

    def test_policy_change_is_denied_by_default(self):
        self.assertFalse(evaluate_action(ActionClass.POLICY_CHANGE).allowed)


class OrchestratorTests(unittest.TestCase):
    def test_empty_input_is_not_consensus(self):
        result = combine_proposals([])
        self.assertEqual(result["status"], "insufficient_evidence")
        self.assertFalse(result["consensus"])
        self.assertFalse(result["execution_authorized"])

    def test_proposals_are_not_execution_authority(self):
        result = combine_proposals([
            SpecialistProposal("MGX", "WAIT", ("evidence-1",), "medium", "WAIT")
        ])
        self.assertEqual(result["status"], "proposal_review")
        self.assertFalse(result["consensus"])
        self.assertFalse(result["execution_authorized"])
        self.assertEqual(result["proposals"][0]["specialist"], "MGX")


class LedgerTests(unittest.TestCase):
    def test_hash_chain_verifies(self):
        ledger = EvidenceLedger()
        ledger.append("observation", {"label": "OBSERVED", "value": "sample"})
        ledger.append("assessment", {"label": "DERIVED", "method": "test"})
        self.assertTrue(ledger.verify())
        self.assertEqual(len(ledger.events), 2)

    def test_invalid_event_rejected(self):
        ledger = EvidenceLedger()
        with self.assertRaises(ValueError):
            ledger.append(" ", {})


if __name__ == "__main__":
    unittest.main()
