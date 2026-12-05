"""MGX pre-trade financial decision council.

Deterministic, evidence-bound research workflow. It never authorizes or executes
orders. A complete council result can only be sent for separate human review.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from enum import Enum
from hashlib import sha256
import json
import re
from math import isfinite
from typing import Iterable


class TradeSide(str, Enum):
    BUY = "BUY"
    SELL = "SELL"


class Stance(str, Enum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    NEUTRAL = "NEUTRAL"
    NO_VIEW = "NO_VIEW"


class CouncilStatus(str, Enum):
    READY_FOR_HUMAN_REVIEW = "READY_FOR_HUMAN_REVIEW"
    WAIT = "WAIT"
    NO_TRADE = "NO_TRADE"
    BLOCKED_BY_RISK = "BLOCKED_BY_RISK"


class RiskDecision(str, Enum):
    PASS = "PASS"
    BLOCK = "BLOCK"


# Exactly sixteen distinct seats. The independent veto officer is outside these seats.
COUNCIL_ROLES = (
    "chair",
    "macro_economist",
    "central_bank_specialist",
    "fundamental_fx_analyst",
    "technical_analyst",
    "smart_money_analyst",
    "price_action_analyst",
    "quantitative_analyst",
    "order_flow_analyst",
    "news_geopolitical_editor",
    "sentiment_positioning_analyst",
    "broker_execution_analyst",
    "capital_allocator",
    "portfolio_risk_analyst",
    "adversarial_critic",
    "synthesis_judge",
)
SUPPORT_THRESHOLD = 12  # 75% of all 16 seats; no majority shortcut.
MIN_AVERAGE_SUPPORT_CONFIDENCE = 0.60


@dataclass(frozen=True)
class TradeProposal:
    proposal_id: str
    instrument_id: str
    hall_id: str
    side: TradeSide
    timeframe: str
    as_of_utc: str
    expires_at_utc: str
    dataset_id: str
    source_ids: tuple[str, ...]
    evidence_ids: tuple[str, ...]
    data_quality_status: str
    proposer_identity_id: str
    proposed_risk_pct: float
    policy_max_risk_pct: float
    dataset_hash: str | None = None


@dataclass(frozen=True)
class MemberOpinion:
    member_id: str
    role: str
    identity_id: str
    stance: Stance
    confidence: float
    rationale: str
    evidence_ids: tuple[str, ...]
    counter_evidence_ids: tuple[str, ...]
    as_of_utc: str
    conflict_disclosed: bool
    probability_for_proposal: float


@dataclass(frozen=True)
class IndependentRiskReview:
    reviewer_identity_id: str
    decision: RiskDecision
    reviewed_at_utc: str
    proposed_risk_pct: float
    approved_max_risk_pct: float
    hard_flags: tuple[str, ...]
    evidence_ids: tuple[str, ...]


@dataclass(frozen=True)
class CouncilResult:
    proposal_id: str
    status: CouncilStatus
    disposition: str
    seats_received: int
    supportive_votes: int
    opposing_votes: int
    neutral_votes: int
    support_ratio: float
    average_support_confidence: float
    reasons: tuple[str, ...]
    evidence_ids: tuple[str, ...]
    human_approval_required: bool = True
    execution_allowed: bool = False


@dataclass(frozen=True)
class PreTradeCouncilEnvelope:
    proposal: TradeProposal
    opinions: tuple[MemberOpinion, ...]
    risk_review: IndependentRiskReview | None
    evaluated_at_utc: str
    result: CouncilResult
    report_hash: str
    human_approval_required: bool = True
    execution_allowed: bool = False


def _utc(value: str) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        return None
    return parsed.astimezone(timezone.utc)


def _valid_probability(value: float) -> bool:
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and isfinite(value)
        and 0.0 <= value <= 1.0
    )


def _valid_percentage(value: float) -> bool:
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and isfinite(value)
        and value > 0.0
    )


def validate_proposal(proposal: TradeProposal) -> tuple[str, ...]:
    errors: list[str] = []
    required = (
        proposal.proposal_id, proposal.instrument_id, proposal.hall_id,
        proposal.timeframe, proposal.dataset_id, proposal.proposer_identity_id,
    )
    if any(not isinstance(value, str) or not value.strip() for value in required):
        errors.append("proposal_identity_incomplete")
    if not isinstance(proposal.side, TradeSide):
        errors.append("invalid_trade_side")
    as_of, expires = _utc(proposal.as_of_utc), _utc(proposal.expires_at_utc)
    if as_of is None or expires is None or (as_of and expires and expires <= as_of):
        errors.append("invalid_proposal_time_window")
    if proposal.data_quality_status != "PASS":
        errors.append("market_data_quality_not_pass")
    if not proposal.source_ids or not proposal.evidence_ids:
        errors.append("proposal_sources_or_evidence_missing")
    if proposal.dataset_hash is not None and (
        not isinstance(proposal.dataset_hash, str)
        or not re.fullmatch(r"[0-9a-fA-F]{64}", proposal.dataset_hash)
    ):
        errors.append("proposal_dataset_hash_invalid")
    if not _valid_percentage(proposal.proposed_risk_pct) or not _valid_percentage(proposal.policy_max_risk_pct):
        errors.append("invalid_risk_percentage")
    elif proposal.proposed_risk_pct > proposal.policy_max_risk_pct:
        errors.append("proposed_risk_exceeds_policy_maximum")
    return tuple(sorted(set(errors)))


def validate_opinions(opinions: Iterable[MemberOpinion]) -> tuple[str, ...]:
    rows = tuple(opinions)
    errors: list[str] = []
    if len(rows) != len(COUNCIL_ROLES):
        errors.append("exactly_sixteen_opinions_required")
    roles = [item.role for item in rows]
    if len(roles) != len(set(roles)):
        errors.append("duplicate_council_role")
    if set(roles) != set(COUNCIL_ROLES):
        errors.append("council_role_coverage_incomplete")
    member_ids = [item.member_id for item in rows]
    identity_ids = [item.identity_id for item in rows]
    if any(not isinstance(x, str) or not x.strip() for x in member_ids + identity_ids):
        errors.append("member_identity_missing")
    if len(member_ids) != len(set(member_ids)):
        errors.append("duplicate_member_id")
    if len(identity_ids) != len(set(identity_ids)):
        errors.append("shared_identity_across_council_seats")
    for item in rows:
        if not isinstance(item.stance, Stance):
            errors.append(f"{item.role}:invalid_stance")
        if not _valid_probability(item.confidence) or not _valid_probability(item.probability_for_proposal):
            errors.append(f"{item.role}:invalid_probability")
        if not isinstance(item.rationale, str) or not item.rationale.strip():
            errors.append(f"{item.role}:rationale_missing")
        if not item.evidence_ids:
            errors.append(f"{item.role}:evidence_missing")
        if item.conflict_disclosed is not True:
            errors.append(f"{item.role}:conflict_not_disclosed")
        if _utc(item.as_of_utc) is None:
            errors.append(f"{item.role}:invalid_as_of_utc")
    return tuple(sorted(set(errors)))


def validate_risk_review(
    proposal: TradeProposal,
    opinions: Iterable[MemberOpinion],
    review: IndependentRiskReview | None,
) -> tuple[str, ...]:
    if review is None:
        return ("independent_risk_review_missing",)
    errors: list[str] = []
    council_ids = {item.identity_id for item in opinions}
    if not review.reviewer_identity_id or review.reviewer_identity_id in council_ids:
        errors.append("risk_reviewer_must_be_independent_of_council")
    if review.reviewer_identity_id == proposal.proposer_identity_id:
        errors.append("risk_reviewer_must_be_independent_of_proposer")
    if _utc(review.reviewed_at_utc) is None:
        errors.append("risk_review_timestamp_invalid")
    if not isinstance(review.decision, RiskDecision):
        errors.append("risk_review_decision_invalid")
    if review.decision != RiskDecision.PASS:
        errors.append("independent_risk_review_blocked")
    if review.hard_flags:
        errors.append("independent_risk_hard_flag")
    if not review.evidence_ids:
        errors.append("risk_review_evidence_missing")
    if (
        not _valid_percentage(review.proposed_risk_pct)
        or not _valid_percentage(review.approved_max_risk_pct)
    ):
        errors.append("risk_review_limits_invalid")
    elif review.proposed_risk_pct > review.approved_max_risk_pct:
        errors.append("risk_review_limit_exceeded")
    if review.proposed_risk_pct != proposal.proposed_risk_pct:
        errors.append("risk_review_proposal_mismatch")
    return tuple(sorted(set(errors)))


def evaluate_pre_trade_council(
    proposal: TradeProposal,
    opinions: Iterable[MemberOpinion],
    risk_review: IndependentRiskReview | None,
    *,
    now_utc: str,
) -> CouncilResult:
    """Evaluate one complete council. Never returns an execution authorization."""
    rows = tuple(opinions)
    reasons = list(validate_proposal(proposal))
    reasons.extend(validate_opinions(rows))
    reasons.extend(validate_risk_review(proposal, rows, risk_review))

    now = _utc(now_utc)
    proposal_as_of = _utc(proposal.as_of_utc)
    expires = _utc(proposal.expires_at_utc)
    if now is None:
        reasons.append("evaluation_time_invalid")
    elif proposal_as_of and now < proposal_as_of:
        reasons.append("evaluation_precedes_proposal_snapshot")
    elif expires and now >= expires:
        reasons.append("proposal_expired")
    if proposal_as_of:
        for item in rows:
            opinion_time = _utc(item.as_of_utc)
            if opinion_time and opinion_time > proposal_as_of:
                reasons.append(f"{item.role}:lookahead_evidence_timestamp")
    if risk_review and proposal_as_of:
        review_time = _utc(risk_review.reviewed_at_utc)
        if review_time and review_time < proposal_as_of:
            reasons.append("risk_review_precedes_proposal_snapshot")

    risk_blockers = {
        "independent_risk_review_missing", "independent_risk_review_blocked",
        "independent_risk_hard_flag", "risk_review_limit_exceeded",
        "risk_review_proposal_mismatch", "risk_reviewer_must_be_independent_of_council",
        "risk_reviewer_must_be_independent_of_proposer", "risk_review_limits_invalid",
        "risk_review_timestamp_invalid", "risk_review_decision_invalid",
        "risk_review_evidence_missing", "risk_review_precedes_proposal_snapshot",
        "proposed_risk_exceeds_policy_maximum",
    }
    if any(reason in risk_blockers for reason in reasons):
        status, disposition = CouncilStatus.BLOCKED_BY_RISK, "BLOCKED_BY_INDEPENDENT_RISK"
    elif reasons:
        status, disposition = CouncilStatus.WAIT, "INCOMPLETE_OR_INVALID_EVIDENCE"
    else:
        target = Stance.BULLISH if proposal.side == TradeSide.BUY else Stance.BEARISH
        opposite = Stance.BEARISH if proposal.side == TradeSide.BUY else Stance.BULLISH
        supportive = [item for item in rows if item.stance == target]
        opposing = [item for item in rows if item.stance == opposite]
        neutral = len(rows) - len(supportive) - len(opposing)
        ratio = len(supportive) / len(COUNCIL_ROLES)
        avg_confidence = (
            sum(item.confidence for item in supportive) / len(supportive)
            if supportive else 0.0
        )
        if len(supportive) >= SUPPORT_THRESHOLD and avg_confidence >= MIN_AVERAGE_SUPPORT_CONFIDENCE:
            status, disposition = CouncilStatus.READY_FOR_HUMAN_REVIEW, "APPROVE_FOR_HUMAN_REVIEW"
        else:
            status, disposition = CouncilStatus.NO_TRADE, "NO_TRADE"
        return CouncilResult(
            proposal.proposal_id, status, disposition, len(rows), len(supportive),
            len(opposing), neutral, ratio, avg_confidence, (),
            tuple(sorted({e for item in rows for e in item.evidence_ids}
                         | set(proposal.evidence_ids)
                         | set(risk_review.evidence_ids if risk_review else ()))),
        )

    supportive = [item for item in rows if proposal.side == TradeSide.BUY and item.stance == Stance.BULLISH
                  or proposal.side == TradeSide.SELL and item.stance == Stance.BEARISH]
    opposing = [item for item in rows if proposal.side == TradeSide.BUY and item.stance == Stance.BEARISH
                or proposal.side == TradeSide.SELL and item.stance == Stance.BULLISH]
    neutral = max(0, len(rows) - len(supportive) - len(opposing))
    ratio = len(supportive) / len(COUNCIL_ROLES)
    avg_confidence = sum(item.confidence for item in supportive) / len(supportive) if supportive else 0.0
    return CouncilResult(
        proposal.proposal_id, status, disposition, len(rows), len(supportive),
        len(opposing), neutral, ratio, avg_confidence, tuple(sorted(set(reasons))),
        tuple(sorted({e for item in rows for e in item.evidence_ids}
                     | set(proposal.evidence_ids)
                     | set(risk_review.evidence_ids if risk_review else ()))),
    )



def _council_envelope_payload(
    proposal: TradeProposal, opinions: tuple[MemberOpinion, ...],
    risk_review: IndependentRiskReview | None, evaluated_at_utc: str,
    result: CouncilResult,
) -> dict:
    return {
        "proposal": asdict(proposal),
        "opinions": [asdict(item) for item in opinions],
        "risk_review": asdict(risk_review) if risk_review is not None else None,
        "evaluated_at_utc": evaluated_at_utc,
        "result": asdict(result),
    }


def _council_envelope_hash(payload: dict) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                     ensure_ascii=False, allow_nan=False).encode("utf-8")
    return sha256(raw).hexdigest()


def evaluate_pre_trade_council_envelope(
    proposal: TradeProposal, opinions: Iterable[MemberOpinion],
    risk_review: IndependentRiskReview | None, *, now_utc: str,
) -> PreTradeCouncilEnvelope:
    """Return a hash-linked envelope around the canonical 16-seat council result."""
    rows = tuple(opinions)
    result = evaluate_pre_trade_council(proposal, rows, risk_review, now_utc=now_utc)
    payload = _council_envelope_payload(proposal, rows, risk_review, now_utc, result)
    return PreTradeCouncilEnvelope(
        proposal, rows, risk_review, now_utc, result,
        _council_envelope_hash(payload),
    )


def verify_pre_trade_council_envelope(envelope: PreTradeCouncilEnvelope) -> bool:
    """Recompute council result and report hash; this is integrity, not a signature."""
    if not isinstance(envelope, PreTradeCouncilEnvelope):
        return False
    if envelope.human_approval_required is not True or envelope.execution_allowed is not False:
        return False
    if not isinstance(envelope.proposal, TradeProposal) or not isinstance(envelope.result, CouncilResult):
        return False
    if (not isinstance(envelope.opinions, tuple)
            or any(not isinstance(item, MemberOpinion) for item in envelope.opinions)
            or (envelope.risk_review is not None
                and not isinstance(envelope.risk_review, IndependentRiskReview))
            or not isinstance(envelope.evaluated_at_utc, str)
            or not isinstance(envelope.report_hash, str)):
        return False
    if not re.fullmatch(r"[0-9a-fA-F]{64}", envelope.report_hash):
        return False
    if not isinstance(envelope.proposal.dataset_hash, str) or not re.fullmatch(
        r"[0-9a-fA-F]{64}", envelope.proposal.dataset_hash,
    ):
        return False
    try:
        expected = evaluate_pre_trade_council(
            envelope.proposal, envelope.opinions, envelope.risk_review,
            now_utc=envelope.evaluated_at_utc,
        )
        if expected != envelope.result:
            return False
        payload = _council_envelope_payload(
            envelope.proposal, envelope.opinions, envelope.risk_review,
            envelope.evaluated_at_utc, envelope.result,
        )
        return _council_envelope_hash(payload) == envelope.report_hash
    except (AttributeError, TypeError, ValueError):
        return False


def brier_score(probability: float, realized_outcome: int) -> float:
    """Score a pre-registered binary forecast; lower is better."""
    if not _valid_probability(probability):
        raise ValueError("probability must be finite and between 0 and 1")
    if isinstance(realized_outcome, bool) or not isinstance(realized_outcome, int) or realized_outcome not in (0, 1):
        raise ValueError("realized_outcome must be integer 0 or 1")
    return (float(probability) - realized_outcome) ** 2
