"""Vote model for the MGX consensus voting engine (shadow research only).

Every voter returns exactly one Vote. Directional voters may answer LONG,
SHORT or ABSTAIN. Context voters (volatility, session, spread, news) are
conditions rather than opinions and may answer ENDORSE, ABSTAIN or BLOCK; the
aggregator applies an ENDORSE to whichever side is being evaluated, and a BLOCK
is an unconditional veto. Nothing here can authorize execution.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import math
import re


class ConsensusError(ValueError):
    """Invalid consensus input or configuration."""


class Side(str, Enum):
    LONG = "LONG"
    SHORT = "SHORT"

    @property
    def opposite(self) -> "Side":
        return Side.SHORT if self is Side.LONG else Side.LONG


class Stance(str, Enum):
    LONG = "LONG"
    SHORT = "SHORT"
    ABSTAIN = "ABSTAIN"
    ENDORSE = "ENDORSE"
    BLOCK = "BLOCK"


class VoterKind(str, Enum):
    DIRECTIONAL = "DIRECTIONAL"
    CONTEXT = "CONTEXT"


_ALLOWED = {
    VoterKind.DIRECTIONAL: {Stance.LONG, Stance.SHORT, Stance.ABSTAIN},
    VoterKind.CONTEXT: {Stance.ENDORSE, Stance.ABSTAIN, Stance.BLOCK},
}
_CODE = re.compile(r"[A-Z][A-Z0-9_]{1,63}")
_NAME = re.compile(r"[a-z][a-z0-9_]{1,31}")


@dataclass(frozen=True)
class Vote:
    voter: str
    kind: VoterKind
    stance: Stance
    confidence: float
    reason: str
    detail: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.voter, str) or _NAME.fullmatch(self.voter) is None:
            raise ConsensusError("voter_name_invalid")
        if not isinstance(self.kind, VoterKind) or not isinstance(self.stance, Stance):
            raise ConsensusError("vote_kind_or_stance_invalid")
        if self.stance not in _ALLOWED[self.kind]:
            raise ConsensusError("stance_not_allowed_for_voter_kind")
        if (isinstance(self.confidence, bool) or not isinstance(self.confidence, (int, float))
                or not math.isfinite(self.confidence) or not 0.0 <= self.confidence <= 1.0):
            raise ConsensusError("confidence_must_be_finite_0_to_1")
        if not isinstance(self.reason, str) or _CODE.fullmatch(self.reason) is None:
            raise ConsensusError("reason_code_invalid")
        if not isinstance(self.detail, str) or len(self.detail) > 240:
            raise ConsensusError("detail_invalid")

    @property
    def participates(self) -> bool:
        return self.stance is not Stance.ABSTAIN


def make_vote(voter: str, kind: VoterKind, stance: Stance, confidence: float,
              reason: str, detail: str = "") -> Vote:
    """Build a Vote with confidence rounded to four decimals (stable audit hashes)."""
    return Vote(voter, kind, stance, round(float(confidence), 4), reason, detail)
