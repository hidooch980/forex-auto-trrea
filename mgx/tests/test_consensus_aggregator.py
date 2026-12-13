import random
import unittest

from mgx.consensus.aggregator import ConsensusConfig, aggregate
from mgx.consensus.model import ConsensusError, Side, Stance, Vote, VoterKind

DIRECTIONAL = ("trend_mtf", "momentum", "market_structure", "dxy_correlation")
CONTEXT = ("volatility_regime", "session", "spread_liquidity", "news_window")


def panel(directional, context, confidence=0.8):
    """Build eight votes from stance names, e.g. ("LONG", "ABSTAIN", ...)."""
    votes = []
    for name, stance in zip(DIRECTIONAL, directional):
        votes.append(Vote(name, VoterKind.DIRECTIONAL, Stance(stance),
                          0.0 if stance == "ABSTAIN" else confidence, "TEST_REASON"))
    for name, stance in zip(CONTEXT, context):
        votes.append(Vote(name, VoterKind.CONTEXT, Stance(stance),
                          0.0 if stance == "ABSTAIN" else confidence, "TEST_REASON"))
    return votes


class QuorumTests(unittest.TestCase):
    def test_eight_of_eight_long_passes(self):
        result = aggregate(panel(["LONG"] * 4, ["ENDORSE"] * 4), ConsensusConfig())
        self.assertTrue(result.passed)
        self.assertEqual(result.side, Side.LONG)
        self.assertEqual((result.agree, result.directional_agree, result.opposite), (8, 4, 0))
        self.assertEqual(result.reason, "QUORUM_MET")

    def test_six_of_eight_short_passes(self):
        votes = panel(["SHORT", "SHORT", "SHORT", "ABSTAIN"], ["ENDORSE", "ENDORSE", "ENDORSE", "ABSTAIN"])
        result = aggregate(votes, ConsensusConfig())
        self.assertTrue(result.passed)
        self.assertEqual(result.side, Side.SHORT)
        self.assertEqual((result.agree, result.participation, result.abstain), (6, 6, 2))

    def test_five_of_eight_fails_on_participation(self):
        votes = panel(["LONG", "LONG", "LONG", "ABSTAIN"], ["ENDORSE", "ENDORSE", "ABSTAIN", "ABSTAIN"])
        result = aggregate(votes, ConsensusConfig())
        self.assertFalse(result.passed)
        self.assertEqual(result.reason, "INSUFFICIENT_PARTICIPATION")

    def test_quorum_not_met_when_one_opposite_is_tolerated(self):
        votes = panel(["LONG", "LONG", "LONG", "SHORT"], ["ENDORSE", "ENDORSE", "ABSTAIN", "ABSTAIN"])
        result = aggregate(votes, ConsensusConfig(veto_opposite_count=2))
        self.assertEqual((result.agree, result.participation), (5, 6))
        self.assertEqual(result.reason, "QUORUM_NOT_MET")
        self.assertFalse(result.passed)

    def test_directional_quorum_required_even_with_all_context_endorsing(self):
        votes = panel(["LONG", "LONG", "ABSTAIN", "ABSTAIN"], ["ENDORSE"] * 4)
        result = aggregate(votes, ConsensusConfig())
        self.assertEqual(result.agree, 6)
        self.assertEqual(result.reason, "DIRECTIONAL_QUORUM_NOT_MET")

    def test_configurable_quorum(self):
        votes = panel(["LONG", "LONG", "LONG", "ABSTAIN"], ["ENDORSE", "ENDORSE", "ABSTAIN", "ABSTAIN"])
        loose = ConsensusConfig(min_agree=5, min_participation=5)
        self.assertTrue(aggregate(votes, loose).passed)
        strict = ConsensusConfig(min_agree=8, min_participation=8, min_directional_agree=4)
        self.assertFalse(aggregate(panel(["LONG"] * 3 + ["ABSTAIN"], ["ENDORSE"] * 4), strict).passed)


class AbstainTests(unittest.TestCase):
    def test_abstain_is_not_an_opposite_vote(self):
        votes = panel(["LONG", "LONG", "LONG", "ABSTAIN"], ["ENDORSE"] * 4)
        result = aggregate(votes, ConsensusConfig())
        self.assertTrue(result.passed)
        self.assertEqual(result.opposite, 0)
        self.assertEqual(result.abstain, 1)

    def test_abstains_lower_participation_not_agreement_ratio(self):
        votes = panel(["LONG", "ABSTAIN", "ABSTAIN", "ABSTAIN"], ["ENDORSE", "ENDORSE", "ABSTAIN", "ABSTAIN"])
        result = aggregate(votes, ConsensusConfig())
        self.assertEqual(result.participation, 3)
        self.assertEqual(result.reason, "INSUFFICIENT_PARTICIPATION")

    def test_all_directional_abstain_is_no_trade(self):
        result = aggregate(panel(["ABSTAIN"] * 4, ["ENDORSE"] * 4), ConsensusConfig())
        self.assertEqual(result.reason, "NO_DIRECTIONAL_VOTES")
        self.assertIsNone(result.side)

    def test_context_abstain_does_not_block(self):
        votes = panel(["LONG"] * 4, ["ENDORSE", "ENDORSE", "ABSTAIN", "ABSTAIN"])
        self.assertTrue(aggregate(votes, ConsensusConfig()).passed)


class VetoTests(unittest.TestCase):
    def test_single_opposite_vote_vetoes_seven_agreeing(self):
        votes = panel(["LONG", "LONG", "LONG", "SHORT"], ["ENDORSE"] * 4)
        result = aggregate(votes, ConsensusConfig())
        self.assertEqual(result.agree, 7)
        self.assertFalse(result.passed)
        self.assertEqual(result.reason, "OPPOSITE_VETO")
        self.assertEqual(result.side, Side.LONG)

    def test_context_block_vetoes_seven_agreeing(self):
        votes = panel(["LONG"] * 4, ["ENDORSE", "ENDORSE", "ENDORSE", "BLOCK"])
        result = aggregate(votes, ConsensusConfig())
        self.assertFalse(result.passed)
        self.assertEqual(result.reason, "BLOCKED_BY_CONTEXT")
        self.assertEqual(result.blocked_by, ("news_window",))

    def test_split_directional_vote_is_a_conflict(self):
        votes = panel(["LONG", "LONG", "SHORT", "SHORT"], ["ENDORSE"] * 4)
        self.assertEqual(aggregate(votes, ConsensusConfig()).reason, "DIRECTIONAL_CONFLICT")

    def test_low_confidence_fails(self):
        votes = panel(["LONG"] * 4, ["ENDORSE"] * 4, confidence=0.3)
        self.assertEqual(aggregate(votes, ConsensusConfig()).reason, "LOW_CONFIDENCE")


class ValidationTests(unittest.TestCase):
    def test_directional_voter_cannot_endorse(self):
        with self.assertRaises(ConsensusError):
            Vote("trend_mtf", VoterKind.DIRECTIONAL, Stance.ENDORSE, 0.5, "X_CODE")

    def test_context_voter_cannot_vote_long(self):
        with self.assertRaises(ConsensusError):
            Vote("session", VoterKind.CONTEXT, Stance.LONG, 0.5, "X_CODE")

    def test_confidence_must_be_finite_unit_interval(self):
        for bad in (-0.1, 1.1, float("nan"), float("inf")):
            with self.assertRaises(ConsensusError):
                Vote("trend_mtf", VoterKind.DIRECTIONAL, Stance.LONG, bad, "X_CODE")

    def test_reason_code_is_required_and_uppercase(self):
        for bad in ("", "lower", "has space"):
            with self.assertRaises(ConsensusError):
                Vote("trend_mtf", VoterKind.DIRECTIONAL, Stance.LONG, 0.5, bad)

    def test_duplicate_voter_rejected(self):
        votes = panel(["LONG"] * 4, ["ENDORSE"] * 4)
        with self.assertRaises(ConsensusError):
            aggregate(votes + [votes[0]], ConsensusConfig())

    def test_config_validation(self):
        votes = panel(["LONG"] * 4, ["ENDORSE"] * 4)
        for bad in (ConsensusConfig(min_agree=9, min_participation=9),
                    ConsensusConfig(min_agree=6, min_participation=5),
                    ConsensusConfig(min_directional_agree=5),
                    ConsensusConfig(min_agree=0),
                    ConsensusConfig(min_mean_confidence=1.5)):
            with self.assertRaises(ConsensusError):
                aggregate(votes, bad)

    def test_result_does_not_depend_on_vote_order(self):
        votes = panel(["LONG", "LONG", "LONG", "ABSTAIN"], ["ENDORSE", "ENDORSE", "ENDORSE", "ABSTAIN"])
        expected = aggregate(votes, ConsensusConfig())
        shuffled = list(votes)
        random.Random(7).shuffle(shuffled)
        got = aggregate(shuffled, ConsensusConfig())
        self.assertEqual((got.passed, got.side, got.reason, got.agree, got.mean_confidence),
                         (expected.passed, expected.side, expected.reason, expected.agree,
                          expected.mean_confidence))


if __name__ == "__main__":
    unittest.main()
