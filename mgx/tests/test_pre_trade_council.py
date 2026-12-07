import unittest
from dataclasses import replace

from mgx.pre_trade_council import (
    COUNCIL_ROLES, CouncilStatus, IndependentRiskReview, MemberOpinion,
    RiskDecision, Stance, TradeProposal, TradeSide, brier_score,
    evaluate_pre_trade_council, evaluate_pre_trade_council_envelope,
    verify_pre_trade_council_envelope, validate_opinions, validate_proposal,
)

NOW = "2026-12-04T12:00:00Z"


def proposal(**overrides):
    values = dict(
        proposal_id="P-001", instrument_id="EURUSD", hall_id="H01",
        side=TradeSide.BUY, timeframe="H1", as_of_utc="2026-12-04T11:55:00Z",
        expires_at_utc="2026-12-04T13:00:00Z", dataset_id="D-001",
        source_ids=("SRC-1",), evidence_ids=("EV-1",),
        data_quality_status="PASS", proposer_identity_id="human-proposer",
        proposed_risk_pct=0.20, policy_max_risk_pct=0.25,
    )
    values.update(overrides)
    return TradeProposal(**values)


def opinions(supportive=12):
    rows = []
    for index, role in enumerate(COUNCIL_ROLES):
        stance = Stance.BULLISH if index < supportive else Stance.BEARISH
        rows.append(MemberOpinion(
            member_id=f"M-{index:02d}", role=role, identity_id=f"ID-{index:02d}",
            stance=stance, confidence=0.80, rationale=f"Reason from {role}",
            evidence_ids=(f"EV-{index:02d}",), counter_evidence_ids=(),
            as_of_utc="2026-12-04T11:50:00Z", conflict_disclosed=True,
            probability_for_proposal=0.80,
        ))
    return tuple(rows)


def risk_review(**overrides):
    values = dict(
        reviewer_identity_id="independent-risk-officer", decision=RiskDecision.PASS,
        reviewed_at_utc="2026-12-04T11:58:00Z", proposed_risk_pct=0.20,
        approved_max_risk_pct=0.25, hard_flags=(), evidence_ids=("RISK-EV-1",),
    )
    values.update(overrides)
    return IndependentRiskReview(**values)


class PreTradeCouncilTests(unittest.TestCase):
    def test_pre_trade_council_envelope_is_recomputed_and_hash_checked(self):
        candidate = proposal(dataset_hash="a" * 64)
        envelope = evaluate_pre_trade_council_envelope(
            candidate, opinions(), risk_review(), now_utc=NOW,
        )
        self.assertEqual(envelope.result.status, CouncilStatus.READY_FOR_HUMAN_REVIEW)
        self.assertTrue(envelope.human_approval_required)
        self.assertFalse(envelope.execution_allowed)
        self.assertTrue(verify_pre_trade_council_envelope(envelope))
        self.assertFalse(verify_pre_trade_council_envelope(
            replace(envelope, report_hash="b" * 64)
        ))
        self.assertFalse(verify_pre_trade_council_envelope(
            replace(envelope, result=replace(envelope.result, reasons=("modified",)))
        ))

    def test_exactly_sixteen_unique_seats(self):
        self.assertEqual(len(COUNCIL_ROLES), 16)
        self.assertEqual(len(set(COUNCIL_ROLES)), 16)

    def test_complete_council_can_only_recommend_human_review(self):
        result = evaluate_pre_trade_council(proposal(), opinions(), risk_review(), now_utc=NOW)
        self.assertEqual(result.status, CouncilStatus.READY_FOR_HUMAN_REVIEW)
        self.assertEqual(result.disposition, "APPROVE_FOR_HUMAN_REVIEW")
        self.assertTrue(result.human_approval_required)
        self.assertFalse(result.execution_allowed)
        self.assertEqual(result.supportive_votes, 12)

    def test_fewer_than_twelve_supportive_votes_means_no_trade(self):
        result = evaluate_pre_trade_council(proposal(), opinions(11), risk_review(), now_utc=NOW)
        self.assertEqual(result.status, CouncilStatus.NO_TRADE)

    def test_missing_seat_fails_closed_to_wait(self):
        result = evaluate_pre_trade_council(proposal(), opinions()[:-1], risk_review(), now_utc=NOW)
        self.assertEqual(result.status, CouncilStatus.WAIT)
        self.assertIn("exactly_sixteen_opinions_required", result.reasons)

    def test_duplicate_roles_fail_closed(self):
        rows = list(opinions())
        rows[-1] = replace(rows[-1], role=rows[0].role)
        self.assertIn("duplicate_council_role", validate_opinions(rows))

    def test_undisclosed_conflict_fails_closed(self):
        rows = list(opinions())
        rows[0] = replace(rows[0], conflict_disclosed=False)
        result = evaluate_pre_trade_council(proposal(), rows, risk_review(), now_utc=NOW)
        self.assertEqual(result.status, CouncilStatus.WAIT)
        self.assertIn("chair:conflict_not_disclosed", result.reasons)

    def test_identity_cannot_fill_multiple_seats(self):
        rows = list(opinions())
        rows[1] = replace(rows[1], identity_id=rows[0].identity_id)
        self.assertIn("shared_identity_across_council_seats", validate_opinions(rows))

    def test_independent_risk_veto_blocks_council(self):
        review = risk_review(decision=RiskDecision.BLOCK, hard_flags=("drawdown_limit",))
        result = evaluate_pre_trade_council(proposal(), opinions(), review, now_utc=NOW)
        self.assertEqual(result.status, CouncilStatus.BLOCKED_BY_RISK)
        self.assertFalse(result.execution_allowed)

    def test_missing_risk_review_blocks_council(self):
        result = evaluate_pre_trade_council(proposal(), opinions(), None, now_utc=NOW)
        self.assertEqual(result.status, CouncilStatus.BLOCKED_BY_RISK)

    def test_risk_reviewer_must_be_outside_council_and_proposer(self):
        result = evaluate_pre_trade_council(
            proposal(), opinions(),
            risk_review(reviewer_identity_id="ID-00"), now_utc=NOW,
        )
        self.assertEqual(result.status, CouncilStatus.BLOCKED_BY_RISK)

    def test_risk_amount_must_match_independent_review(self):
        result = evaluate_pre_trade_council(
            proposal(), opinions(),
            risk_review(proposed_risk_pct=0.15), now_utc=NOW,
        )
        self.assertEqual(result.status, CouncilStatus.BLOCKED_BY_RISK)
        self.assertIn("risk_review_proposal_mismatch", result.reasons)

    def test_expired_proposal_waits(self):
        result = evaluate_pre_trade_council(
            proposal(expires_at_utc="2026-12-04T11:59:00Z"),
            opinions(), risk_review(), now_utc=NOW,
        )
        self.assertEqual(result.status, CouncilStatus.WAIT)
        self.assertIn("proposal_expired", result.reasons)

    def test_stale_or_invalid_market_data_waits(self):
        result = evaluate_pre_trade_council(
            proposal(data_quality_status="STALE"), opinions(), risk_review(), now_utc=NOW,
        )
        self.assertEqual(result.status, CouncilStatus.WAIT)
        self.assertIn("market_data_quality_not_pass", result.reasons)

    def test_lookahead_opinion_is_rejected(self):
        rows = list(opinions())
        rows[0] = replace(rows[0], as_of_utc="2026-12-04T12:01:00Z")
        result = evaluate_pre_trade_council(proposal(), rows, risk_review(), now_utc=NOW)
        self.assertEqual(result.status, CouncilStatus.WAIT)
        self.assertIn("chair:lookahead_evidence_timestamp", result.reasons)

    def test_policy_risk_cap_is_enforced(self):
        result = evaluate_pre_trade_council(
            proposal(proposed_risk_pct=0.30), opinions(), risk_review(proposed_risk_pct=0.30),
            now_utc=NOW,
        )
        self.assertEqual(result.status, CouncilStatus.BLOCKED_BY_RISK)
        self.assertIn("proposed_risk_exceeds_policy_maximum", result.reasons)

    def test_risk_percentages_are_not_mistaken_for_probabilities(self):
        candidate = proposal(proposed_risk_pct=1.2, policy_max_risk_pct=1.5)
        review = risk_review(proposed_risk_pct=1.2, approved_max_risk_pct=1.5)
        result = evaluate_pre_trade_council(candidate, opinions(), review, now_utc=NOW)
        self.assertEqual(result.status, CouncilStatus.READY_FOR_HUMAN_REVIEW)

    def test_missing_evidence_in_any_seat_waits(self):
        rows = list(opinions())
        rows[4] = replace(rows[4], evidence_ids=())
        result = evaluate_pre_trade_council(proposal(), rows, risk_review(), now_utc=NOW)
        self.assertEqual(result.status, CouncilStatus.WAIT)
        self.assertIn("technical_analyst:evidence_missing", result.reasons)

    def test_brier_score_rewards_calibrated_forecast(self):
        self.assertLess(brier_score(0.9, 1), brier_score(0.6, 1))

    def test_brier_score_rejects_invalid_probability(self):
        with self.assertRaises(ValueError):
            brier_score(1.2, 1)


if __name__ == "__main__":
    unittest.main()
