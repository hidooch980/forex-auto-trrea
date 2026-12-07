"""Tests for fail-closed operational readiness evidence."""
import unittest

from mgx.production_readiness import (
    OperationalGateEvidence,
    REQUIRED_OPERATIONAL_GATES,
    ReadinessEvidenceError,
    assess_production_readiness,
)


AS_OF = "2026-12-05T12:00:00Z"


def complete_evidence():
    return tuple(
        OperationalGateEvidence(
            gate=gate,
            verified=True,
            evidence_ref=f"evidence:{gate}",
            verified_at_utc="2026-12-05T10:00:00Z",
            expires_at_utc="2026-12-06T10:00:00Z",
        )
        for gate in REQUIRED_OPERATIONAL_GATES
    )


class ProductionReadinessTests(unittest.TestCase):
    def test_empty_evidence_is_blocked_with_all_gates_missing(self):
        result = assess_production_readiness((), as_of_utc=AS_OF)
        self.assertEqual(result.status, "PRODUCTION_BLOCKED")
        self.assertEqual(result.missing_gates, REQUIRED_OPERATIONAL_GATES)
        self.assertFalse(result.production_authorized)
        self.assertFalse(result.execution_allowed)

    def test_complete_evidence_only_reaches_independent_review(self):
        result = assess_production_readiness(complete_evidence(), as_of_utc=AS_OF)
        self.assertEqual(result.status, "READY_FOR_INDEPENDENT_REVIEW")
        self.assertEqual(result.satisfied_gates, REQUIRED_OPERATIONAL_GATES)
        self.assertTrue(result.human_signoff_required)
        self.assertFalse(result.production_authorized)
        self.assertFalse(result.execution_allowed)

    def test_unverified_gate_blocks(self):
        rows = list(complete_evidence())
        rows[0] = OperationalGateEvidence(
            rows[0].gate, False, rows[0].evidence_ref, rows[0].verified_at_utc
        )
        result = assess_production_readiness(rows, as_of_utc=AS_OF)
        self.assertEqual(result.status, "PRODUCTION_BLOCKED")
        self.assertIn("gate_not_verified", result.invalid_evidence[0][1])

    def test_expired_evidence_blocks(self):
        rows = list(complete_evidence())
        rows[0] = OperationalGateEvidence(
            rows[0].gate, True, rows[0].evidence_ref,
            rows[0].verified_at_utc, "2026-12-05T11:59:59Z"
        )
        result = assess_production_readiness(rows, as_of_utc=AS_OF)
        self.assertEqual(result.status, "PRODUCTION_BLOCKED")
        self.assertIn("evidence_expired", result.invalid_evidence[0][1])

    def test_future_evidence_blocks(self):
        rows = list(complete_evidence())
        rows[0] = OperationalGateEvidence(
            rows[0].gate, True, rows[0].evidence_ref,
            "2026-12-05T12:00:01Z"
        )
        result = assess_production_readiness(rows, as_of_utc=AS_OF)
        self.assertIn("evidence_from_future", result.invalid_evidence[0][1])

    def test_duplicate_gate_is_rejected(self):
        rows = list(complete_evidence())
        rows.append(rows[0])
        with self.assertRaises(ReadinessEvidenceError):
            assess_production_readiness(rows, as_of_utc=AS_OF)

    def test_unknown_gate_evidence_blocks_even_when_all_required_gates_are_present(self):
        rows = list(complete_evidence())
        rows.append(OperationalGateEvidence(
            "unrecognized_gate", True, "evidence:unknown",
            "2026-12-05T10:00:00Z",
        ))
        result = assess_production_readiness(rows, as_of_utc=AS_OF)
        self.assertEqual(result.status, "PRODUCTION_BLOCKED")
        self.assertIn(("unrecognized_gate", ("unknown_gate",)), result.invalid_evidence)
        self.assertFalse(result.production_authorized)
        self.assertFalse(result.execution_allowed)

    def test_unhashable_gate_name_is_rejected_as_domain_error(self):
        rows = list(complete_evidence())
        rows.append(OperationalGateEvidence(
            ["not", "a", "gate"], True, "evidence:malformed",
            "2026-12-05T10:00:00Z",
        ))
        with self.assertRaisesRegex(ReadinessEvidenceError, "gate_name_must_be_nonempty_string"):
            assess_production_readiness(rows, as_of_utc=AS_OF)

    def test_non_iterable_evidence_is_rejected_as_domain_error(self):
        with self.assertRaisesRegex(ReadinessEvidenceError, "evidence_must_be_iterable"):
            assess_production_readiness(None, as_of_utc=AS_OF)

    def test_naive_cutoff_is_rejected(self):
        with self.assertRaises(ReadinessEvidenceError):
            assess_production_readiness((), as_of_utc="2026-12-05T12:00:00")

    def test_untyped_evidence_is_rejected(self):
        with self.assertRaises(ReadinessEvidenceError):
            assess_production_readiness((object(),), as_of_utc=AS_OF)


if __name__ == "__main__":
    unittest.main()
