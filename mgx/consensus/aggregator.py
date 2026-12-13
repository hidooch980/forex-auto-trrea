"""Quorum aggregation of voter output into a side proposal (or no trade)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from mgx.consensus.model import ConsensusError, Side, Stance, Vote, VoterKind

CONFIG_VERSION = "consensus.v1"


@dataclass(frozen=True)
class ConsensusConfig:
    """Quorum rule. Defaults: 6 of 8 agree, 3 of the 4 directional voters agree."""
    min_agree: int = 6
    min_directional_agree: int = 3
    min_participation: int = 6
    veto_opposite_count: int = 1
    min_mean_confidence: float = 0.55
    version: str = CONFIG_VERSION

    def validate(self, voter_count: int, directional_count: int) -> None:
        for name in ("min_agree", "min_directional_agree", "min_participation", "veto_opposite_count"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ConsensusError(name + "_must_be_positive_integer")
        if not self.min_agree <= voter_count or not self.min_participation <= voter_count:
            raise ConsensusError("quorum_exceeds_voter_count")
        if not 1 <= self.min_directional_agree <= directional_count:
            raise ConsensusError("min_directional_agree_out_of_range")
        if self.min_participation < self.min_agree:
            raise ConsensusError("min_participation_below_min_agree")
        if not 0.0 <= float(self.min_mean_confidence) <= 1.0:
            raise ConsensusError("min_mean_confidence_out_of_range")


@dataclass(frozen=True)
class ConsensusResult:
    passed: bool
    side: Side | None
    reason: str
    agree: int
    directional_agree: int
    opposite: int
    participation: int
    abstain: int
    blocked_by: tuple[str, ...]
    mean_confidence: float
    votes: tuple[Vote, ...]


def aggregate(votes: Sequence[Vote], config: ConsensusConfig) -> ConsensusResult:
    """Apply the quorum rule. Checks run in a fixed order; the first failure is the reason."""
    rows = tuple(votes)
    if any(not isinstance(v, Vote) for v in rows):
        raise ConsensusError("votes_must_be_vote_objects")
    if len({v.voter for v in rows}) != len(rows):
        raise ConsensusError("duplicate_voter_name")
    directional = [v for v in rows if v.kind is VoterKind.DIRECTIONAL]
    config.validate(len(rows), len(directional))

    longs = sum(1 for v in directional if v.stance is Stance.LONG)
    shorts = sum(1 for v in directional if v.stance is Stance.SHORT)
    blocked = tuple(v.voter for v in rows if v.stance is Stance.BLOCK)
    endorse = [v for v in rows if v.stance is Stance.ENDORSE]
    abstain = sum(1 for v in rows if v.stance is Stance.ABSTAIN)

    side = Side.LONG if longs > shorts else Side.SHORT if shorts > longs else None
    if side is None:
        agreeing, opposite, directional_agree = [], 0, 0
    else:
        agreeing = [v for v in directional if v.stance.value == side.value] + endorse
        opposite = shorts if side is Side.LONG else longs
        directional_agree = longs if side is Side.LONG else shorts
    participation = len(agreeing) + opposite
    mean_conf = round(sum(v.confidence for v in agreeing) / len(agreeing), 4) if agreeing else 0.0

    def result(passed: bool, reason: str) -> ConsensusResult:
        return ConsensusResult(passed, side, reason,
                               len(agreeing), directional_agree, opposite, participation,
                               abstain, blocked, mean_conf, rows)

    if blocked:
        return result(False, "BLOCKED_BY_CONTEXT")
    if longs == 0 and shorts == 0:
        return result(False, "NO_DIRECTIONAL_VOTES")
    if side is None:
        return result(False, "DIRECTIONAL_CONFLICT")
    if opposite >= config.veto_opposite_count:
        return result(False, "OPPOSITE_VETO")
    if participation < config.min_participation:
        return result(False, "INSUFFICIENT_PARTICIPATION")
    if len(agreeing) < config.min_agree:
        return result(False, "QUORUM_NOT_MET")
    if directional_agree < config.min_directional_agree:
        return result(False, "DIRECTIONAL_QUORUM_NOT_MET")
    if mean_conf < config.min_mean_confidence:
        return result(False, "LOW_CONFIDENCE")
    return result(True, "QUORUM_MET")
