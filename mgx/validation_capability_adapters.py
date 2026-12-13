"""Walk-forward and frozen-holdout validation adapter for the single MGXCore.

Only operator-supplied, already-recorded trade outcomes are consumed. This
adapter does not fetch prices, simulate fills, tune strategies or authorize
orders. A report is admissible only when its integrity hash verifies and its
validation disposition is PASS_FOR_HUMAN_REVIEW.
"""
from __future__ import annotations

from dataclasses import dataclass

from mgx.orchestrator import CapabilityBinding, ResearchRequest
from mgx.strategy_validation import (
    StrategyTradeResult, ValidationPolicy, ValidationDisposition,
    WalkForwardFold, validate_strategy, verify_strategy_validation_report,
)
from mgx.think_tank import EvidencePacket, Stance


@dataclass(frozen=True)
class StrategyValidationResearchContext:
    strategy_id: str
    strategy_version_hash: str
    folds: tuple[WalkForwardFold, ...]
    frozen_holdout: tuple[StrategyTradeResult, ...]
    holdout_frozen: bool
    policy: ValidationPolicy


def _validate_strategy_context(request: ResearchRequest) -> EvidencePacket:
    context = request.strategy_validation_context
    if not isinstance(context, StrategyValidationResearchContext):
        raise ValueError("strategy_validation_context_missing_or_invalid")
    if context.holdout_frozen is not True:
        raise ValueError("strategy_holdout_not_frozen")
    if not isinstance(context.folds, tuple) or not context.folds:
        raise ValueError("strategy_walk_forward_folds_missing")
    if not isinstance(context.frozen_holdout, tuple) or not context.frozen_holdout:
        raise ValueError("strategy_frozen_holdout_missing")
    if not isinstance(context.policy, ValidationPolicy):
        raise ValueError("strategy_validation_policy_missing")
    report = validate_strategy(
        strategy_id=context.strategy_id,
        strategy_version_hash=context.strategy_version_hash,
        instrument_id=request.instrument_id,
        as_of_utc=request.as_of_utc,
        folds=context.folds,
        frozen_holdout=context.frozen_holdout,
        holdout_frozen=context.holdout_frozen,
        policy=context.policy,
    )
    if not verify_strategy_validation_report(report):
        raise ValueError("strategy_validation_report_integrity_failed")
    if report.disposition is not ValidationDisposition.PASS_FOR_HUMAN_REVIEW:
        raise ValueError("strategy_validation_not_pass_for_human_review")
    if not report.source_ids or not report.evidence_ids or not report.dataset_ids:
        raise ValueError("strategy_validation_provenance_missing")
    return EvidencePacket(
        packet_id=f"{request.request_id}:strategy-validation",
        department_id="D11",
        specialist_role_id="T11",
        stance=Stance.NO_VIEW,
        evidence_ids=tuple(sorted(set(report.evidence_ids + (
            "report:" + report.report_hash,
            "dataset-manifest:" + report.dataset_manifest_hash,
        )))),
        source_ids=report.source_ids,
        dataset_id="+".join(report.dataset_ids),
        as_of_utc=request.as_of_utc,
        quality_status="PASS",
        limitations=(
            "offline_operator_supplied_trade_outcomes_only",
            "walk_forward_and_frozen_holdout_report_hash:" + report.report_hash,
            "strategy_validation_is_not_a_profit_guarantee",
            "human_review_required",
            "execution_authority_not_granted",
            "multiple_testing_correction_is_not_claimed",
        ),
    )


def build_validation_capabilities() -> tuple[CapabilityBinding, ...]:
    """Expose D11 validation through the canonical MGXCore registry."""
    return (
        CapabilityBinding(
            "strategy_walk_forward_validation",
            "D11",
            _validate_strategy_context,
        ),
    )
