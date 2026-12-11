import unittest
from dataclasses import replace

from mgx.independent_risk_gate import IndependentReviewRequest, assess_independent_gate
from mgx.financial_intelligence_architecture import (
    ENGINE_CONTRACTS, ImplementationState, ResearchDisposition, ResearchPacket,
    evaluate_research_gate, validate_engine_registry,
)


def packet(**changes):
    values = dict(
        packet_id="R-001", instrument_id="EURUSD", timeframe="H1",
        as_of_utc="2026-12-04T12:00:00Z", source_ids=("S1",),
        evidence_ids=("E1",), dataset_hash="a"*64, data_quality="PASS",
        cost_model_complete=True, strategy_validation="PASS",
        risk_disposition="PASS", independent_risk_reviewer_id="risk-reviewer",
        proposer_identity_id="researcher", prop_firm_account=False,
        prop_compliance_disposition="NOT_APPLICABLE",
        adversarial_review_complete=True, material_conflict=False,
        critical_audit_flags=(),
        strategy_validation_hash="b"*64,
        pre_trade_council_hash="c"*64,
        independent_review_report=assess_independent_gate(
            IndependentReviewRequest(
                decision_id="R-001", proposer_identity_id="researcher",
                reviewer_identity_id="independent-reviewer",
                risk_officer_identity_id="risk-reviewer",
                auditor_identity_id="auditor",
                evidence_hash="a"*64, data_quality_status="PASS",
                compliance_status="PASS", critical_risk_flags=(),
                unresolved_conflicts=(), reviewer_signature="test-signature",
            ),
            signature_verifier=lambda identity, payload, signature: (
                identity == "independent-reviewer" and signature == "test-signature"
            ),
        ),
    )
    values.update(changes)
    return ResearchPacket(**values)


class FinancialIntelligenceArchitectureTests(unittest.TestCase):
    def test_exactly_sixteen_unique_engine_contracts(self):
        validate_engine_registry()
        self.assertEqual(len(ENGINE_CONTRACTS), 16)
        self.assertEqual(len({x.engine_id for x in ENGINE_CONTRACTS}), 16)

    def test_existing_modules_are_reused(self):
        by_id={x.engine_id:x for x in ENGINE_CONTRACTS}
        self.assertIn("mgx/brokers.py",by_id["BROKER"].existing_modules)
        self.assertIn("modules/ftmo_compliance",by_id["PROP"].existing_modules)
        self.assertIn("mgx/phase2_services.py",by_id["RISK"].existing_modules)

    def test_complete_packet_only_reaches_human_review(self):
        result=evaluate_research_gate(packet())
        self.assertEqual(result.disposition,ResearchDisposition.READY_FOR_HUMAN_REVIEW)
        self.assertTrue(result.human_approval_required)
        self.assertFalse(result.execution_allowed)

    def test_missing_provenance_fails_closed(self):
        result=evaluate_research_gate(packet(source_ids=(),evidence_ids=()))
        self.assertEqual(result.disposition,ResearchDisposition.INSUFFICIENT_DATA)

    def test_invalid_or_non_utc_timestamp_fails_closed(self):
        result=evaluate_research_gate(packet(as_of_utc="2026-12-04T12:00:00+02:00"))
        self.assertEqual(result.disposition,ResearchDisposition.INSUFFICIENT_DATA)
        self.assertIn("as_of_must_be_valid_utc",result.reasons)

    def test_invalid_dataset_hash_fails_closed(self):
        result=evaluate_research_gate(packet(dataset_hash="not-a-sha256"))
        self.assertEqual(result.disposition,ResearchDisposition.INSUFFICIENT_DATA)
        self.assertIn("dataset_hash_must_be_sha256",result.reasons)

    def test_missing_strategy_validation_hash_fails_closed(self):
        result=evaluate_research_gate(packet(strategy_validation_hash=None))
        self.assertEqual(result.disposition,ResearchDisposition.INSUFFICIENT_DATA)
        self.assertIn("strategy_validation_hash_missing_or_invalid",result.reasons)

    def test_malformed_strategy_validation_hash_fails_closed(self):
        result=evaluate_research_gate(packet(strategy_validation_hash="not-a-hash"))
        self.assertEqual(result.disposition,ResearchDisposition.INSUFFICIENT_DATA)
        self.assertIn("strategy_validation_hash_missing_or_invalid",result.reasons)

    def test_missing_pre_trade_council_hash_fails_closed(self):
        result=evaluate_research_gate(packet(pre_trade_council_hash=None))
        self.assertEqual(result.disposition,ResearchDisposition.INSUFFICIENT_DATA)
        self.assertIn("pre_trade_council_hash_missing_or_invalid",result.reasons)

    def test_malformed_pre_trade_council_hash_fails_closed(self):
        result=evaluate_research_gate(packet(pre_trade_council_hash="xyz"))
        self.assertEqual(result.disposition,ResearchDisposition.INSUFFICIENT_DATA)
        self.assertIn("pre_trade_council_hash_missing_or_invalid",result.reasons)

    def test_bad_quality_fails_closed(self):
        result=evaluate_research_gate(packet(data_quality="QUARANTINED"))
        self.assertEqual(result.disposition,ResearchDisposition.INSUFFICIENT_DATA)

    def test_prop_rules_have_independent_blocking_priority(self):
        result=evaluate_research_gate(packet(prop_firm_account=True,prop_compliance_disposition="FAIL"))
        self.assertEqual(result.disposition,ResearchDisposition.BLOCKED_BY_PROP_RULES)

    def test_risk_veto_blocks_even_complete_packet(self):
        result=evaluate_research_gate(packet(risk_disposition="VETO"))
        self.assertEqual(result.disposition,ResearchDisposition.BLOCKED_BY_RISK)

    def test_risk_reviewer_must_be_separate_from_proposer(self):
        result=evaluate_research_gate(packet(independent_risk_reviewer_id="researcher"))
        self.assertEqual(result.disposition,ResearchDisposition.BLOCKED_BY_RISK)

    def test_missing_independent_signature_attestation_blocks(self):
        result = evaluate_research_gate(packet(independent_review_report=None))
        self.assertEqual(result.disposition, ResearchDisposition.BLOCKED_BY_RISK)

    def test_independent_attestation_must_bind_dataset_and_risk_officer(self):
        report = packet().independent_review_report
        from dataclasses import replace as dc_replace
        result = evaluate_research_gate(packet(
            independent_review_report=dc_replace(report, evidence_hash="d"*64)
        ))
        self.assertEqual(result.disposition, ResearchDisposition.BLOCKED_BY_RISK)

    def test_strategy_validation_required(self):
        result=evaluate_research_gate(packet(strategy_validation="SHADOW_ONLY"))
        self.assertEqual(result.disposition,ResearchDisposition.REJECT)

    def test_cost_model_required(self):
        result=evaluate_research_gate(packet(cost_model_complete=False))
        self.assertEqual(result.disposition,ResearchDisposition.INSUFFICIENT_DATA)

    def test_adversarial_review_required(self):
        result=evaluate_research_gate(packet(adversarial_review_complete=False))
        self.assertEqual(result.disposition,ResearchDisposition.WAIT)

    def test_dissent_blocks_without_erasing_dissent(self):
        result=evaluate_research_gate(packet(material_conflict=True))
        self.assertEqual(result.disposition,ResearchDisposition.CONFLICTED_NO_TRADE)

    def test_audit_flags_block(self):
        result=evaluate_research_gate(packet(critical_audit_flags=("journal_chain_invalid",)))
        self.assertEqual(result.disposition,ResearchDisposition.INSUFFICIENT_DATA)

    def test_no_engine_claims_full_implementation_without_audit(self):
        self.assertTrue(all(x.implementation_state is not ImplementationState.IMPLEMENTED for x in ENGINE_CONTRACTS))


if __name__ == "__main__":
    unittest.main()
