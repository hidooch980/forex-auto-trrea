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

if __name__=="__main__": unittest.main()
