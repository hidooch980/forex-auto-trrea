import unittest
from mgx.decision_registry import (DecisionEvidenceRegistry, DecisionState,
    DecisionRegistryError, EvidenceKind)

NOW="2026-12-04T12:00:00Z"

class DecisionEvidenceRegistryTests(unittest.TestCase):
    def setUp(self):
        self.registry=DecisionEvidenceRegistry()
        self.registry.register_evidence(evidence_id="ev1",subject_id="EURUSD",
            kind=EvidenceKind.MARKET_DATA,title="OHLCV snapshot",source_ids=("provider-x",),
            dataset_id="ds1",captured_at_utc=NOW,recorded_at_utc=NOW,
            content_hash="sha256:abc",quality_status="PASS")
        self.registry.register_evidence(evidence_id="ev2",subject_id="EURUSD",
            kind=EvidenceKind.RESEARCH,title="Counter thesis",source_ids=("research-y",),
            dataset_id="ds2",captured_at_utc=NOW,recorded_at_utc=NOW,
            content_hash="sha256:def",quality_status="PASS")

    def decision(self, **kw):
        args=dict(decision_id="d1",subject_id="EURUSD",title="Research decision",
            proposal="Keep research-only",owner_identity_id="owner-1",created_at_utc=NOW,
            supporting_evidence_ids=("ev1",),contradicting_evidence_ids=("ev2",),
            assumptions=("data representative",),alternatives_considered=("wait",),
            invalidation_conditions=("source revoked",))
        args.update(kw)
        return self.registry.record_decision(**args)

    def test_register_evidence_and_decision(self):
        d=self.decision()
        self.assertEqual(d.state,DecisionState.PROPOSED)
        self.assertEqual(len(self.registry.evidence_records),2)
        self.assertTrue(self.registry.verify())

    def test_decision_requires_evidence(self):
        with self.assertRaises(DecisionRegistryError):
            self.decision(supporting_evidence_ids=())

    def test_unknown_evidence_rejected(self):
        with self.assertRaises(DecisionRegistryError):
            self.decision(supporting_evidence_ids=("missing",))

    def test_subject_mismatch_rejected(self):
        self.registry.register_evidence(evidence_id="ev3",subject_id="GBPUSD",
            kind=EvidenceKind.MARKET_DATA,title="Other asset",source_ids=("src",),
            dataset_id="ds3",captured_at_utc=NOW,recorded_at_utc=NOW,
            content_hash="sha256:ghi",quality_status="PASS")
        with self.assertRaises(DecisionRegistryError):
            self.decision(supporting_evidence_ids=("ev3",))

    def test_failed_quality_evidence_rejected(self):
        self.registry.register_evidence(evidence_id="ev4",subject_id="EURUSD",
            kind=EvidenceKind.MARKET_DATA,title="Bad quality",source_ids=("src",),
            dataset_id="ds4",captured_at_utc=NOW,recorded_at_utc=NOW,
            content_hash="sha256:jkl",quality_status="FAIL")
        with self.assertRaises(DecisionRegistryError):
            self.decision(supporting_evidence_ids=("ev4",))

    def test_review_requires_independent_identity(self):
        self.decision()
        with self.assertRaises(DecisionRegistryError):
            self.registry.review_decision(review_id="r1",decision_id="d1",
                reviewer_identity_id="owner-1",reviewer_role="INDEPENDENT_REVIEWER",
                outcome=DecisionState.READY_FOR_REVIEW,rationale="review",reviewed_at_utc=NOW)

    def test_only_final_reviewer_can_record_approval(self):
        self.decision()
        with self.assertRaises(DecisionRegistryError):
            self.registry.review_decision(review_id="r1",decision_id="d1",
                reviewer_identity_id="reviewer-1",reviewer_role="INDEPENDENT_REVIEWER",
                outcome=DecisionState.APPROVED,rationale="approve",reviewed_at_utc=NOW)

    def test_self_asserted_owner_role_cannot_approve(self):
        self.decision()
        with self.assertRaisesRegex(DecisionRegistryError, "authenticated_owner_workflow"):
            self.registry.review_decision(review_id="r1",decision_id="d1",
                reviewer_identity_id="owner-final",reviewer_role="OWNER_FINAL_REVIEW",
                outcome=DecisionState.APPROVED,rationale="claimed owner approval",
                reviewed_at_utc=NOW)
        self.assertEqual(self.registry.decisions[0].state,DecisionState.PROPOSED)

    def test_rebuild_from_ledger(self):
        self.decision()
        rebuilt=DecisionEvidenceRegistry(self.registry.ledger)
        self.assertEqual(rebuilt.decisions[0].decision_id,"d1")
        self.assertEqual(len(rebuilt.evidence_records),2)


    def test_multiple_evidence_items_for_same_subject_survive_rebuild(self):
        rebuilt=DecisionEvidenceRegistry(self.registry.ledger)
        self.assertEqual({e.evidence_id for e in rebuilt.evidence_records},{"ev1","ev2"})

    def test_nonterminal_review_state_survives_ledger_replay(self):
        self.decision()
        self.registry.review_decision(review_id="r-replay",decision_id="d1",
            reviewer_identity_id="reviewer-2",reviewer_role="INDEPENDENT_REVIEWER",
            outcome=DecisionState.NEEDS_MORE_EVIDENCE,rationale="more evidence required",
            reviewed_at_utc=NOW)
        rebuilt=DecisionEvidenceRegistry(self.registry.ledger)
        self.assertEqual(rebuilt.decisions[0].decision_id,"d1")
        self.assertEqual(rebuilt.decisions[0].state,DecisionState.NEEDS_MORE_EVIDENCE)
        self.assertEqual(rebuilt.decisions[0].latest_review_event_id,"r-replay")

    def test_terminal_decision_cannot_be_reviewed_again(self):
        self.decision()
        self.registry.review_decision(review_id="r1",decision_id="d1",
            reviewer_identity_id="owner-final",reviewer_role="OWNER_FINAL_REVIEW",
            outcome=DecisionState.REJECTED,rationale="reject",reviewed_at_utc=NOW)
        with self.assertRaises(DecisionRegistryError):
            self.registry.review_decision(review_id="r2",decision_id="d1",
                reviewer_identity_id="reviewer-2",reviewer_role="INDEPENDENT_REVIEWER",
                outcome=DecisionState.READY_FOR_REVIEW,rationale="retry",reviewed_at_utc=NOW)

if __name__=="__main__": unittest.main()
