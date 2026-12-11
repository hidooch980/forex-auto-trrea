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
        reviewer_signature="reviewer-signed",
        risk_officer_signature="risk-signed",
        auditor_signature="auditor-signed",
    )
    values.update(changes)
    return IndependentReviewRequest(**values)


def verifier(role, identity, payload, signature):
    expected = {
        ("reviewer", "reviewer"): "reviewer-signed",
        ("risk_officer", "risk"): "risk-signed",
        ("auditor", "auditor"): "auditor-signed",
    }
    return expected.get((role, identity)) == signature and '"decision_id":"decision-1"' in payload


class IndependentRiskGateTests(unittest.TestCase):
    def test_missing_verifier_blocks_even_complete_review(self):
        report = assess_independent_gate(request(), signature_verifier=None)
        self.assertEqual(report.status, "BLOCKED")
        self.assertFalse(report.approval_granted)
        self.assertFalse(report.execution_allowed)

    def test_three_verified_signatures_only_advance_to_human_review(self):
        report = assess_independent_gate(request(), signature_verifier=verifier)
        self.assertEqual(report.status, "READY_FOR_HUMAN_REVIEW")
        self.assertFalse(report.approval_granted)
        self.assertFalse(report.execution_allowed)

    def test_missing_risk_or_auditor_signature_blocks(self):
        for changed, reason in (
            ({"risk_officer_signature": ""}, "risk_officer_signature_missing"),
            ({"auditor_signature": ""}, "auditor_signature_missing"),
        ):
            report = assess_independent_gate(request(**changed), signature_verifier=verifier)
            self.assertEqual(report.status, "BLOCKED")
            self.assertEqual(report.reason, reason)
            self.assertFalse(report.execution_allowed)

    def test_any_one_invalid_independent_signature_blocks(self):
        for changed, reason in (
            ({"reviewer_signature": "forged"}, "reviewer_signature_not_verified"),
            ({"risk_officer_signature": "forged"}, "risk_officer_signature_not_verified"),
            ({"auditor_signature": "forged"}, "auditor_signature_not_verified"),
        ):
            report = assess_independent_gate(request(**changed), signature_verifier=verifier)
            self.assertEqual(report.status, "BLOCKED")
            self.assertEqual(report.reason, reason)
            self.assertFalse(report.approval_granted)
            self.assertFalse(report.execution_allowed)

    def test_role_separation_and_risk_veto(self):
        duplicate = assess_independent_gate(
            request(auditor_identity_id="proposer"), signature_verifier=verifier,
        )
        self.assertEqual(duplicate.reason, "separation_of_duties_violation")
        veto = assess_independent_gate(
            request(critical_risk_flags=("daily_loss_limit_breached",)),
            signature_verifier=verifier,
        )
        self.assertEqual(veto.status, "VETOED")
        self.assertFalse(veto.execution_allowed)

    def test_signatures_bind_the_entire_canonical_payload(self):
        from mgx.independent_risk_gate import _canonical_payload

        original = request()
        expected_payload = _canonical_payload(original)

        def strict_verifier(role, identity, payload, signature):
            expected = {
                ("reviewer", "reviewer"): "reviewer-signed",
                ("risk_officer", "risk"): "risk-signed",
                ("auditor", "auditor"): "auditor-signed",
            }
            return payload == expected_payload and expected.get((role, identity)) == signature

        accepted = assess_independent_gate(original, signature_verifier=strict_verifier)
        self.assertEqual(accepted.status, "READY_FOR_HUMAN_REVIEW")
        self.assertFalse(accepted.approval_granted)
        self.assertFalse(accepted.execution_allowed)

        changed = request(evidence_hash=hashlib.sha256(b"tampered evidence").hexdigest())
        rejected = assess_independent_gate(changed, signature_verifier=strict_verifier)
        self.assertEqual(rejected.status, "BLOCKED")
        self.assertIn("_signature_not_verified", rejected.reason)
        self.assertFalse(rejected.approval_granted)
        self.assertFalse(rejected.execution_allowed)

    def test_truthy_non_boolean_signature_verifier_result_is_rejected(self):
        report = assess_independent_gate(
            request(), signature_verifier=lambda role, identity, payload, signature: 1,
        )
        self.assertEqual(report.status, "BLOCKED")
        self.assertIn("_signature_not_verified", report.reason)
        self.assertFalse(report.approval_granted)
        self.assertFalse(report.execution_allowed)

    def test_verifier_exceptions_fail_closed_for_each_independent_role(self):
        for failing_role in ("reviewer", "risk_officer", "auditor"):
            def raising_verifier(role, identity, payload, signature):
                if role == failing_role:
                    raise RuntimeError("identity provider unavailable")
                return True

            with self.subTest(role=failing_role):
                report = assess_independent_gate(
                    request(), signature_verifier=raising_verifier,
                )
                self.assertEqual(report.status, "BLOCKED")
                self.assertEqual(report.reason, failing_role + "_signature_not_verified")
                self.assertFalse(report.approval_granted)
                self.assertFalse(report.execution_allowed)

    def test_quality_compliance_and_conflict_fail_closed(self):
        for changed in (
            {"data_quality_status": "REVIEW"},
            {"compliance_status": "UNKNOWN"},
            {"unresolved_conflicts": ("price_source_conflict",)},
        ):
            report = assess_independent_gate(request(**changed), signature_verifier=verifier)
            self.assertEqual(report.status, "BLOCKED")
            self.assertFalse(report.execution_allowed)


if __name__ == "__main__":
    unittest.main()
