import unittest

from mgx.brokers import (
    BrokerDossier, Criterion, Evidence, EvidenceKind, Finding,
)
from mgx.orchestrator import CanonicalState, MGXCore, ResearchRequest
from mgx.think_tank import DossierStatus
from mgx.broker_capability_adapters import (
    BrokerResearchContext, build_broker_capabilities,
)


ASOF = "2026-12-11T00:00:00Z"


def dossier(*, fail_license=False, stale=False, include_all=True):
    kinds = {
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
    }
    evidence = tuple(
        Evidence(
            evidence_id="ev-" + criterion,
            kind=kind,
            title="Synthetic test evidence for " + criterion,
            url="https://evidence.example/" + criterion,
            checked_at_utc="2024-01-01T00:00:00Z" if stale else ASOF,
        )
        for criterion, kind in kinds.items()
    )
    criteria = tuple(
        Criterion(
            criterion_id=criterion,
            finding=(
                Finding.VERIFIED_FAIL
                if fail_license and criterion == "license_entity_match"
                else Finding.VERIFIED_PASS
            ),
            evidence_ids=("ev-" + criterion,),
        )
        for criterion in (list(kinds) if include_all else list(kinds)[:2])
    )
    return BrokerDossier(
        broker_id="synthetic-broker",
        brand_name="Synthetic Broker",
        legal_entity="Synthetic Broker Ltd",
        client_jurisdiction="Synthetic jurisdiction",
        regulator="Synthetic regulator",
        license_number="TEST-ONLY-NOT-A-LICENSE",
        assessed_at_utc=ASOF,
        evidence=evidence,
        criteria=criteria,
    )


def request(broker_context=None):
    return ResearchRequest(
        request_id="d09-test",
        instrument_id="EURUSD",
        hall_id="H01",
        as_of_utc=ASOF,
        required_departments=("D09",),
        minimum_evidence_packets=1,
        broker_context=broker_context,
    )


class BrokerCapabilityAdapterTests(unittest.TestCase):
    def core(self):
        return MGXCore(build_broker_capabilities())

    def test_complete_evidence_enters_core_as_research_only(self):
        result = self.core().run_research(request(BrokerResearchContext(dossier())))
        self.assertEqual(result.failed_capabilities, ())
        self.assertEqual(result.dossier.status, DossierStatus.READY_FOR_HUMAN_REVIEW)
        self.assertEqual(result.canonical_state, CanonicalState.WAIT_HUMAN_REVIEW)
        self.assertFalse(result.execution_allowed)
        self.assertIsNone(result.command)
        self.assertIn("D09", result.dossier.departments_covered)
        lineage = result.dossier.packet_lineage[0]
        self.assertIn("https://evidence.example/license_entity_match", lineage.source_ids)
        self.assertIn("ev-license_entity_match", lineage.evidence_ids)

    def test_missing_dossier_fails_closed(self):
        result = self.core().run_research(request())
        self.assertEqual(result.failed_capabilities, ("broker_due_diligence",))
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)

    def test_regulatory_identity_hard_stop_fails_closed(self):
        result = self.core().run_research(
            request(BrokerResearchContext(dossier(fail_license=True)))
        )
        self.assertEqual(result.failed_capabilities, ("broker_due_diligence",))
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)

    def test_insufficient_evidence_fails_closed(self):
        result = self.core().run_research(
            request(BrokerResearchContext(dossier(include_all=False)))
        )
        self.assertEqual(result.failed_capabilities, ("broker_due_diligence",))
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)

    def test_stale_evidence_fails_closed(self):
        result = self.core().run_research(
            request(BrokerResearchContext(dossier(stale=True)))
        )
        self.assertEqual(result.failed_capabilities, ("broker_due_diligence",))
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)

    def test_dossier_asof_mismatch_fails_closed(self):
        result = self.core().run_research(
            request(BrokerResearchContext(dossier().__class__(
                **{**dossier().__dict__, "assessed_at_utc": "2026-12-10T00:00:00Z"}
            )))
        )
        self.assertEqual(result.failed_capabilities, ("broker_due_diligence",))
        self.assertEqual(result.canonical_state, CanonicalState.NO_TRADE)

    def test_packet_is_not_a_broker_recommendation_or_trade_signal(self):
        packet = build_broker_capabilities()[0].run(
            request(BrokerResearchContext(dossier()))
        )
        self.assertEqual(packet.stance.value, "NO_VIEW")
        self.assertEqual(packet.quality_status, "PASS")
        self.assertIn("research_only_candidate_not_an_endorsement", packet.limitations)
        self.assertIn("execution_authority_not_granted", packet.limitations)


if __name__ == "__main__":
    unittest.main()
