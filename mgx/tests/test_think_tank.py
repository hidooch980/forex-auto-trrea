import unittest
from mgx.think_tank import (
    DossierStatus, EvidencePacket, Stance, THOUGHT_ROLES,
    synthesize_dossier, validate_thought_roles,
)

ASOF="2026-12-04T12:00:00Z"

def packet(pid, dept, stance=Stance.NEUTRAL, **kwargs):
    values=dict(packet_id=pid, department_id=dept, specialist_role_id="T01",
                stance=stance, evidence_ids=(f"e-{pid}",), source_ids=(f"s-{pid}",),
                dataset_id="dataset-1", as_of_utc=ASOF, quality_status="PASS")
    values.update(kwargs)
    return EvidencePacket(**values)

class CentralBrainTests(unittest.TestCase):
    def setUp(self):
        self.packets=(packet("p1","D01",Stance.BULLISH),packet("p2","D02"),packet("p3","D03"))
    def test_sixteen_thought_roles_and_independent_functions(self):
        self.assertEqual(len(THOUGHT_ROLES),16)
        self.assertEqual(validate_thought_roles(),())
    def test_synthesis_ready_is_human_review_only(self):
        result=synthesize_dossier(dossier_id="d1",instrument_id="EURUSD",hall_id="H01",as_of_utc=ASOF,packets=self.packets)
        self.assertEqual(result.status,DossierStatus.READY_FOR_HUMAN_REVIEW)
        self.assertEqual(result.disposition,"RESEARCH_ONLY_HUMAN_REVIEW")
    def test_missing_evidence_fails_closed(self):
        bad=packet("p1","D01",evidence_ids=())
        result=synthesize_dossier(dossier_id="d1",instrument_id="EURUSD",hall_id="H01",as_of_utc=ASOF,packets=(bad,)+self.packets[1:])
        self.assertEqual(result.status,DossierStatus.INSUFFICIENT_EVIDENCE)
    def test_quality_failure_fails_closed(self):
        bad=packet("p1","D01",quality_status="QUARANTINE")
        result=synthesize_dossier(dossier_id="d1",instrument_id="EURUSD",hall_id="H01",as_of_utc=ASOF,packets=(bad,)+self.packets[1:])
        self.assertEqual(result.status,DossierStatus.INSUFFICIENT_EVIDENCE)
    def test_independent_veto_blocks(self):
        veto=packet("p1","D01",independent_veto=True)
        result=synthesize_dossier(dossier_id="d1",instrument_id="EURUSD",hall_id="H01",as_of_utc=ASOF,packets=(veto,)+self.packets[1:])
        self.assertEqual(result.status,DossierStatus.BLOCKED_BY_RISK_OR_AUDIT)
    def test_hard_risk_blocks(self):
        risk=packet("p1","D01",hard_risk_flag=True)
        result=synthesize_dossier(dossier_id="d1",instrument_id="EURUSD",hall_id="H01",as_of_utc=ASOF,packets=(risk,)+self.packets[1:])
        self.assertEqual(result.status,DossierStatus.BLOCKED_BY_RISK_OR_AUDIT)
    def test_bull_bear_conflict_is_no_trade_not_vote(self):
        conflict=(packet("p1","D01",Stance.BULLISH),packet("p2","D02",Stance.BEARISH),packet("p3","D03"))
        result=synthesize_dossier(dossier_id="d1",instrument_id="EURUSD",hall_id="H01",as_of_utc=ASOF,packets=conflict)
        self.assertEqual(result.status,DossierStatus.CONFLICTED_NO_TRADE)
    def test_required_department_coverage(self):
        result=synthesize_dossier(dossier_id="d1",instrument_id="EURUSD",hall_id="H01",as_of_utc=ASOF,packets=self.packets,required_departments=("D01","D02","D10"))
        self.assertEqual(result.status,DossierStatus.INSUFFICIENT_EVIDENCE)
    def test_unknown_hall_rejected(self):
        result=synthesize_dossier(dossier_id="d1",instrument_id="EURUSD",hall_id="H99",as_of_utc=ASOF,packets=self.packets)
        self.assertEqual(result.status,DossierStatus.INSUFFICIENT_EVIDENCE)



    def test_shared_evidence_id_with_same_lineage_is_allowed(self):
        shared = packet("p2", "D02", evidence_ids=("shared-evidence",),
                        source_ids=("shared-source",), dataset_id="shared-dataset")
        first = packet("p1", "D01", evidence_ids=("shared-evidence",),
                       source_ids=("shared-source",), dataset_id="shared-dataset")
        third = packet("p3", "D03")
        result = synthesize_dossier(
            dossier_id="d1", instrument_id="EURUSD", hall_id="H01",
            as_of_utc=ASOF, packets=(first, shared, third),
        )
        self.assertEqual(result.status, DossierStatus.READY_FOR_HUMAN_REVIEW)
        self.assertEqual(result.evidence_ids.count("shared-evidence"), 1)

    def test_shared_evidence_id_with_different_dataset_is_rejected(self):
        first = packet("p1", "D01", evidence_ids=("reused-id",),
                       source_ids=("source-a",), dataset_id="dataset-a")
        second = packet("p2", "D02", evidence_ids=("reused-id",),
                        source_ids=("source-a",), dataset_id="dataset-b")
        result = synthesize_dossier(
            dossier_id="d1", instrument_id="EURUSD", hall_id="H01",
            as_of_utc=ASOF, packets=(first, second, self.packets[2]),
        )
        self.assertEqual(result.status, DossierStatus.INSUFFICIENT_EVIDENCE)
        self.assertIn("evidence_identity_collision:reused-id", result.governance_flags)

    def test_shared_evidence_id_with_different_source_is_rejected(self):
        first = packet("p1", "D01", evidence_ids=("reused-id",),
                       source_ids=("source-a",), dataset_id="dataset-a")
        second = packet("p2", "D02", evidence_ids=("reused-id",),
                        source_ids=("source-b",), dataset_id="dataset-a")
        result = synthesize_dossier(
            dossier_id="d1", instrument_id="EURUSD", hall_id="H01",
            as_of_utc=ASOF, packets=(first, second, self.packets[2]),
        )
        self.assertEqual(result.status, DossierStatus.INSUFFICIENT_EVIDENCE)
        self.assertIn("evidence_identity_collision:reused-id", result.governance_flags)

    def test_invalid_packet_type_fails_closed_without_exception(self):
        result=synthesize_dossier(
            dossier_id="d1", instrument_id="EURUSD", hall_id="H01",
            as_of_utc=ASOF, packets=(object(),)+self.packets[1:],
        )
        self.assertEqual(result.status,DossierStatus.INSUFFICIENT_EVIDENCE)

    def test_packet_timestamp_mismatch_fails_closed(self):
        bad=packet("p1","D01",as_of_utc="2026-12-05T12:00:00Z")
        result=synthesize_dossier(
            dossier_id="d1", instrument_id="EURUSD", hall_id="H01",
            as_of_utc=ASOF, packets=(bad,)+self.packets[1:],
        )
        self.assertEqual(result.status,DossierStatus.INSUFFICIENT_EVIDENCE)
        self.assertIn("packet_asof_mismatch:p1",result.governance_flags)

    def test_invalid_stance_type_fails_closed_without_exception(self):
        bad=packet("p1","D01",stance="BULLISH")
        result=synthesize_dossier(
            dossier_id="d1", instrument_id="EURUSD", hall_id="H01",
            as_of_utc=ASOF, packets=(bad,)+self.packets[1:],
        )
        self.assertEqual(result.status,DossierStatus.INSUFFICIENT_EVIDENCE)

    def test_malformed_governance_flag_is_blocked(self):
        bad=packet("p1","D01",independent_veto="false")
        result=synthesize_dossier(
            dossier_id="d1", instrument_id="EURUSD", hall_id="H01",
            as_of_utc=ASOF, packets=(bad,)+self.packets[1:],
        )
        self.assertEqual(result.status,DossierStatus.BLOCKED_BY_RISK_OR_AUDIT)

    def test_duplicate_packet_identity_fails_closed(self):
        duplicate=packet("p1","D02")
        result=synthesize_dossier(
            dossier_id="d1", instrument_id="EURUSD", hall_id="H01",
            as_of_utc=ASOF, packets=(self.packets[0],duplicate,self.packets[2]),
        )
        self.assertEqual(result.status,DossierStatus.INSUFFICIENT_EVIDENCE)

    def test_boolean_minimum_packet_count_is_rejected_without_exception(self):
        result=synthesize_dossier(
            dossier_id="d1", instrument_id="EURUSD", hall_id="H01",
            as_of_utc=ASOF, packets=self.packets, minimum_evidence_packets=True,
        )
        self.assertEqual(result.status,DossierStatus.INSUFFICIENT_EVIDENCE)



    def test_invalid_dossier_timestamp_fails_closed(self):
        result=synthesize_dossier(
            dossier_id="d1", instrument_id="EURUSD", hall_id="H01",
            as_of_utc="not-a-timestamp", packets=self.packets,
        )
        self.assertEqual(result.status,DossierStatus.INSUFFICIENT_EVIDENCE)
        self.assertIn("invalid_dossier_asof_utc",result.governance_flags)

    def test_non_utc_packet_timestamp_fails_closed(self):
        bad=packet("p1","D01",as_of_utc="2026-12-04T13:00:00+01:00")
        result=synthesize_dossier(
            dossier_id="d1", instrument_id="EURUSD", hall_id="H01",
            as_of_utc=ASOF, packets=(bad,)+self.packets[1:],
        )
        self.assertEqual(result.status,DossierStatus.INSUFFICIENT_EVIDENCE)
        self.assertIn("invalid_packet_asof_utc:p1",result.governance_flags)



    def test_non_iterable_packet_collection_fails_closed(self):
        result=synthesize_dossier(
            dossier_id="d1", instrument_id="EURUSD", hall_id="H01",
            as_of_utc=ASOF, packets=None,
        )
        self.assertEqual(result.status,DossierStatus.INSUFFICIENT_EVIDENCE)
        self.assertIn("research_packets_must_be_iterable",result.governance_flags)


if __name__=="__main__": unittest.main()
