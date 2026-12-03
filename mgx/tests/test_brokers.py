import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from brokers import (
    BrokerDossier, Criterion, Evidence, EvidenceKind, Finding,
    assess_broker, build_mt5_handoff,
)


NOW = datetime(2026, 12, 3, tzinfo=timezone.utc).isoformat()


def dossier(*, fail_license=False, include_all=True, stale=False):
    evidence = tuple(
        Evidence(
            evidence_id=f"ev-{key}",
            kind={
                "license_entity_match": EvidenceKind.REGULATOR_REGISTER,
                "client_funds_protection": EvidenceKind.LEGAL_DOCUMENT,
                "withdrawal_reliability": EvidenceKind.INDEPENDENT_TEST,
                "negative_balance_protection": EvidenceKind.CLIENT_AGREEMENT,
                "execution_quality": EvidenceKind.EXECUTION_REPORT,
                "total_cost_transparency": EvidenceKind.FEE_SCHEDULE,
                "instrument_contract_quality": EvidenceKind.PLATFORM_DOCUMENTATION,
                "mt5_platform_compatibility": EvidenceKind.PLATFORM_DOCUMENTATION,
                "complaints_and_enforcement": EvidenceKind.REGULATOR_WARNING,
                "support_and_dispute_process": EvidenceKind.CLIENT_AGREEMENT,
            }[key],
            title=f"Evidence for {key}",
            url=f"https://evidence.example/{key}",
            checked_at_utc=(datetime(2024, 1, 1, tzinfo=timezone.utc) if stale else datetime(2026, 12, 1, tzinfo=timezone.utc)).isoformat(),
        )
        for key in (
            "license_entity_match", "client_funds_protection", "withdrawal_reliability",
            "negative_balance_protection", "execution_quality", "total_cost_transparency",
            "instrument_contract_quality", "mt5_platform_compatibility",
            "complaints_and_enforcement", "support_and_dispute_process",
        )
    )
    criteria = []
    for item in evidence:
        finding = Finding.VERIFIED_PASS
        if fail_license and item.evidence_id == "ev-license_entity_match":
            finding = Finding.VERIFIED_FAIL
        criteria.append(Criterion(item.evidence_id[3:], finding, (item.evidence_id,)))
    if not include_all:
        criteria = criteria[:2]
    return BrokerDossier(
        broker_id="test-broker-001", brand_name="Test Broker",
        legal_entity="Test Broker Ltd", client_jurisdiction="Example jurisdiction",
        regulator="Example regulator", license_number="TEST-ONLY",
        assessed_at_utc=NOW, evidence=evidence, criteria=tuple(criteria),
    )


class BrokerAssessmentTests(unittest.TestCase):
    def test_complete_positive_evidence_is_research_candidate_only(self):
        result = assess_broker(dossier(), now_utc=NOW)
        self.assertEqual(result.status, "RESEARCH_ONLY_CANDIDATE")
        self.assertEqual(result.score, 100.0)
        self.assertEqual(result.evidence_coverage_percent, 100.0)

    def test_missing_criteria_are_unknown_not_pass(self):
        result = assess_broker(dossier(include_all=False), now_utc=NOW)
        self.assertEqual(result.status, "INSUFFICIENT_EVIDENCE")
        self.assertLess(result.evidence_coverage_percent, 70.0)
        self.assertGreater(len(result.unknown_criteria), 0)

    def test_regulatory_identity_failure_is_hard_stop(self):
        result = assess_broker(dossier(fail_license=True), now_utc=NOW)
        self.assertEqual(result.status, "BLOCKED_HARD_STOP")
        self.assertIn("license_entity_match", result.hard_stops)

    def test_stale_evidence_does_not_count_as_verified(self):
        result = assess_broker(dossier(stale=True), now_utc=NOW)
        self.assertEqual(result.status, "INSUFFICIENT_EVIDENCE")
        self.assertEqual(result.evidence_coverage_percent, 0.0)

    def test_verified_finding_requires_evidence(self):
        d = dossier()
        criteria = (Criterion("license_entity_match", Finding.VERIFIED_PASS, ()),)
        with self.assertRaises(ValueError):
            assess_broker(BrokerDossier(
                d.broker_id, d.brand_name, d.legal_entity, d.client_jurisdiction,
                d.regulator, d.license_number, d.assessed_at_utc, d.evidence, criteria,
            ), now_utc=NOW)

    def test_https_evidence_is_required(self):
        d = dossier()
        evidence = (Evidence("ev", EvidenceKind.REGULATOR_REGISTER, "Register", "http://bad.example",
                             NOW),)
        with self.assertRaises(ValueError):
            assess_broker(BrokerDossier(
                d.broker_id, d.brand_name, d.legal_entity, d.client_jurisdiction,
                d.regulator, d.license_number, NOW, evidence, (),
            ), now_utc=NOW)

    def test_handoff_never_enables_trading_or_contains_credentials(self):
        d = dossier()
        a = assess_broker(d, now_utc=NOW)
        handoff = build_mt5_handoff(d, a, demo_test_passed=True, owner_approved=True)
        self.assertFalse(handoff["enabled"])
        self.assertFalse(handoff["execution_permissions"]["place_orders"])
        self.assertEqual(handoff["instrument_specs"], [])
        self.assertTrue(handoff["no_credentials_or_account_secrets"])

    def test_future_assessment_timestamp_is_rejected(self):
        d = dossier()
        future = (datetime(2027, 1, 1, tzinfo=timezone.utc)).isoformat()
        with self.assertRaises(ValueError):
            assess_broker(BrokerDossier(
                d.broker_id, d.brand_name, d.legal_entity, d.client_jurisdiction,
                d.regulator, d.license_number, future, d.evidence, d.criteria,
            ), now_utc=NOW)



if __name__ == "__main__":
    unittest.main()
