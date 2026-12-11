import hashlib
import unittest

from mgx.independent_risk_gate import (
    IndependentReviewRequest, assess_independent_gate,
)


def request(**changes):
    values = dict(
        decision_id="decision-1",
        proposer_identity_id="proposer",
        reviewer_identity_id="reviewer",
        risk_officer_identity_id="risk",
        auditor_identity_id="auditor",
        evidence_hash=hashlib.sha256(b"evidence").hexdigest(),
        data_quality_status="PASS",
        compliance_status="PASS",
        critical_risk_flags=(),
        unresolved_conflicts=(),
        reviewer_signature="signed",
    )
    values.update(changes)
    return IndependentReviewRequest(**values)


class IndependentRiskGateTests(unittest.TestCase):
    def test_missing_verifier_blocks_even_complete_review(self):
        report = assess_independent_gate(request(), signature_verifier=None)
        self.assertEqual(report.status, "BLOCKED")
        self.assertFalse(report.approval_granted)
        self.assertFalse(report.execution_allowed)

    def test_verified_signature_only_advances_to_human_review(self):
        verifier = lambda identity, payload, signature: (
            identity == "reviewer" and signature == "signed" and '"decision_id":"decision-1"' in payload
        )
        report = assess_independent_gate(request(), signature_verifier=verifier)
        self.assertEqual(report.status, "READY_FOR_HUMAN_REVIEW")
        self.assertFalse(report.approval_granted)
        self.assertFalse(report.execution_allowed)

    def test_role_separation_and_risk_veto(self):
        duplicate = assess_independent_gate(
            request(auditor_identity_id="proposer"),
            signature_verifier=lambda *_: True,
        )
        self.assertEqual(duplicate.reason, "separation_of_duties_violation")
        veto = assess_independent_gate(
            request(critical_risk_flags=("daily_loss_limit_breached",)),
            signature_verifier=lambda *_: True,
        )
        self.assertEqual(veto.status, "VETOED")

    def test_quality_compliance_and_conflict_fail_closed(self):
        for changed in (
            {"data_quality_status": "REVIEW"},
            {"compliance_status": "UNKNOWN"},
            {"unresolved_conflicts": ("price_source_conflict",)},
        ):
            report = assess_independent_gate(
                request(**changed), signature_verifier=lambda *_: True,
            )
            self.assertEqual(report.status, "BLOCKED")


if __name__ == "__main__":
    unittest.main()
