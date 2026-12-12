"""Risk capability adapters for the single MGXCore.

Only explicit, provenance-bearing snapshots and owner-supplied policy limits are
accepted. The adapters never use guard defaults, fetch data, or authorize orders.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
from math import isclose, isfinite

from mgx.orchestrator import CapabilityBinding, ResearchRequest
from mgx.portfolio_risk_guard import (
    PortfolioLimits, PortfolioSnapshot, TradeIntent, evaluate_portfolio,
)
from mgx.risk_behavior_guard import (
    AccountRisk, BehaviorMetrics, RiskLimits, TradeProposal, evaluate_trade,
)
from mgx.think_tank import EvidencePacket, Stance


@dataclass(frozen=True)
class RiskResearchContext:
    """Immutable risk inputs with explicit source, dataset and policy lineage."""

    account_snapshot: AccountRisk
    behavior_metrics: BehaviorMetrics
    trade_proposal: TradeProposal
    portfolio_snapshot: PortfolioSnapshot
    trade_intent: TradeIntent
    portfolio_limits: PortfolioLimits
    behavior_limits: RiskLimits
    account_snapshot_id: str
    portfolio_snapshot_id: str
    behavior_dataset_id: str
    proposed_trade_id: str
    policy_id: str
    policy_version: str
    account_source_id: str
    portfolio_source_id: str
    behavior_source_id: str
    policy_source_id: str
    account_as_of_utc: str
    portfolio_as_of_utc: str
    behavior_as_of_utc: str
    max_snapshot_age_seconds: float = 120.0


def _parse_utc(value: str, field: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError(f"{field}_must_be_iso8601") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field}_must_be_timezone_aware")
    return parsed.astimezone(timezone.utc)


def _digest(value: object) -> str:
    payload = json.dumps(value, sort_keys=True, ensure_ascii=False,
                         separators=(",", ":"), default=str, allow_nan=False)
    return "sha256:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _validate_context(request: ResearchRequest) -> RiskResearchContext:
    context = request.risk_context
    if not isinstance(context, RiskResearchContext):
        raise ValueError("risk_research_context_missing_or_invalid")
    required = (
        context.account_snapshot_id, context.portfolio_snapshot_id,
        context.behavior_dataset_id, context.proposed_trade_id,
        context.policy_id, context.policy_version, context.account_source_id,
        context.portfolio_source_id, context.behavior_source_id,
        context.policy_source_id,
    )
    if any(not isinstance(value, str) or not value.strip() for value in required):
        raise ValueError("risk_provenance_or_policy_identity_missing")
    if not isinstance(context.portfolio_limits, PortfolioLimits):
        raise ValueError("explicit_portfolio_limits_required")
    if not isinstance(context.behavior_limits, RiskLimits):
        raise ValueError("explicit_behavior_limits_required")
    if not isinstance(context.account_snapshot, AccountRisk):
        raise ValueError("account_risk_snapshot_missing")
    if not isinstance(context.behavior_metrics, BehaviorMetrics):
        raise ValueError("behavior_metrics_missing")
    if not isinstance(context.trade_proposal, TradeProposal):
        raise ValueError("trade_proposal_missing")
    if not isinstance(context.portfolio_snapshot, PortfolioSnapshot):
        raise ValueError("portfolio_snapshot_missing")
    if not isinstance(context.trade_intent, TradeIntent):
        raise ValueError("trade_intent_missing")
    # Both guards must evaluate the same proposed risk. Otherwise one guard
    # could approve a smaller percentage while the portfolio guard evaluates
    # a materially larger USD stop-risk (or vice versa).
    equity = context.portfolio_snapshot.equity_usd
    stop_risk_usd = context.trade_intent.stop_risk_usd
    proposal_risk_pct = context.trade_proposal.risk_pct
    if (not isinstance(equity, (int, float)) or isinstance(equity, bool)
            or not isfinite(float(equity)) or equity <= 0):
        raise ValueError("portfolio_equity_invalid")
    if (not isinstance(stop_risk_usd, (int, float)) or isinstance(stop_risk_usd, bool)
            or not isfinite(float(stop_risk_usd)) or stop_risk_usd < 0):
        raise ValueError("proposed_stop_risk_invalid")
    if (not isinstance(proposal_risk_pct, (int, float)) or isinstance(proposal_risk_pct, bool)
            or not isfinite(float(proposal_risk_pct)) or proposal_risk_pct < 0):
        raise ValueError("proposed_risk_pct_invalid")
    calculated_risk_pct = float(stop_risk_usd) / float(equity) * 100.0
    if not isclose(float(proposal_risk_pct), calculated_risk_pct, rel_tol=1e-6, abs_tol=1e-6):
        raise ValueError("risk_percentage_usd_amount_mismatch")
    if context.trade_proposal.has_stop_loss is not (stop_risk_usd > 0):
        raise ValueError("stop_loss_and_stop_risk_mismatch")
    if context.trade_proposal.market_data_valid != context.trade_intent.market_data_valid:
        raise ValueError("risk_guards_market_data_state_mismatch")
    age_limit = context.max_snapshot_age_seconds
    if (isinstance(age_limit, bool) or not isinstance(age_limit, (int, float))
            or not isfinite(float(age_limit)) or age_limit <= 0):
        raise ValueError("max_snapshot_age_seconds_invalid")
    asof = _parse_utc(request.as_of_utc, "request_asof")
    for field in ("account_as_of_utc", "portfolio_as_of_utc", "behavior_as_of_utc"):
        age = (asof - _parse_utc(getattr(context, field), field)).total_seconds()
        if age < 0 or age > age_limit:
            raise ValueError(f"{field}_stale_or_future")
    # Reject unsafe or nonsensical policy values rather than trusting dataclass defaults.
    for field, value in vars(context.portfolio_limits).items():
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(float(value)) or value < 0:
            raise ValueError(f"portfolio_policy_{field}_invalid")
    for field, value in vars(context.behavior_limits).items():
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(float(value)) or value < 0:
            raise ValueError(f"behavior_policy_{field}_invalid")
    if context.behavior_limits.max_trade_risk_pct <= 0:
        raise ValueError("behavior_policy_max_trade_risk_pct_invalid")
    return context


def _portfolio_risk(request: ResearchRequest) -> EvidencePacket:
    context = _validate_context(request)
    decision = evaluate_portfolio(
        context.portfolio_snapshot, context.trade_intent, context.portfolio_limits
    )
    evidence = _digest({
        "portfolio_snapshot_id": context.portfolio_snapshot_id,
        "proposed_trade_id": context.proposed_trade_id,
        "policy_id": context.policy_id,
        "policy_version": context.policy_version,
        "decision": decision,
    })
    return EvidencePacket(
        packet_id=f"{request.request_id}:portfolio-risk",
        department_id="D10",
        specialist_role_id="T15",
        stance=Stance.NO_VIEW,
        evidence_ids=(evidence,),
        source_ids=(context.portfolio_source_id, context.policy_source_id),
        dataset_id=context.portfolio_snapshot_id,
        as_of_utc=request.as_of_utc,
        quality_status="PASS" if decision.approved else "FAIL",
        limitations=decision.reasons,
        independent_veto=not decision.approved,
    )


def _behavior_risk(request: ResearchRequest) -> EvidencePacket:
    context = _validate_context(request)
    decision = evaluate_trade(
        context.account_snapshot, context.trade_proposal,
        context.behavior_metrics, context.behavior_limits,
    )
    evidence = _digest({
        "account_snapshot_id": context.account_snapshot_id,
        "behavior_dataset_id": context.behavior_dataset_id,
        "proposed_trade_id": context.proposed_trade_id,
        "policy_id": context.policy_id,
        "policy_version": context.policy_version,
        "decision": decision,
    })
    return EvidencePacket(
        packet_id=f"{request.request_id}:behavior-risk",
        department_id="D10",
        specialist_role_id="T15",
        stance=Stance.NO_VIEW,
        evidence_ids=(evidence,),
        source_ids=(context.account_source_id, context.behavior_source_id,
                    context.policy_source_id),
        dataset_id=context.behavior_dataset_id,
        as_of_utc=request.as_of_utc,
        quality_status="PASS" if decision.approved else "FAIL",
        limitations=decision.reasons + decision.behavior_flags,
        independent_veto=not decision.approved,
    )


def build_risk_capabilities() -> tuple[CapabilityBinding, ...]:
    """Register both independent risk vetoes inside the one MGXCore."""
    return (
        CapabilityBinding("portfolio_risk_veto", "D10", _portfolio_risk),
        CapabilityBinding("behavior_risk_veto", "D10", _behavior_risk),
    )
