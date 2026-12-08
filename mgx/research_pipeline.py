"""MGX MIEDS-to-financial-research and Account Survival orchestration.

This module composes caller-supplied, point-in-time evidence. It never fetches
market data, creates an executable trade instruction, or grants execution
authority. Account-specific evaluation is opt-in for general research and
mandatory through MGXIntegratedStore.evaluate_account_research_pipeline().
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import re
from typing import Iterable, Mapping

from mgx.account_survival import (
    AccountGuardError,
    AccountLimitPolicy,
    AccountProfile,
    AccountSnapshot,
    AccountType,
    AccountTwin,
    GuardResult,
    PermissionDecision,
    PermissionStatus,
    PositionRisk,
    PositionSizeRequest,
    PropRuleSet,
    TradePermissionGateway,
    TradeProposal as AccountTradeProposal,
    evaluate_account,
)
from mgx.financial_intelligence_architecture import (
    ResearchDisposition,
    ResearchGateResult,
    ResearchPacket,
    assert_no_execution_authority,
    evaluate_research_gate,
)
from mgx.gfimac import FusionResult
from mgx.economic_event_gate import EconomicEventGateReport, is_economic_event_gate_clear
from mgx.portfolio_currency_exposure import PortfolioCurrencyExposureReport
from mgx.currency_exposure_risk import (
    CurrencyExposurePolicy, CurrencyExposureRiskDecision,
    CurrencyRiskPolicyError, evaluate_currency_exposure_policy,
)
from mgx.account_currency_valuation import (
    AccountCurrencyRiskDecision, AccountCurrencyRiskPolicy,
    AccountCurrencyValuationError, AccountCurrencyValuationReport,
    evaluate_account_currency_risk,
)
from mgx.mieds import Opportunity, OpportunityScanReport
from mgx.pre_trade_council import (
    CouncilStatus, PreTradeCouncilEnvelope, verify_pre_trade_council_envelope,
)
from mgx.strategy_validation import (
    StrategyValidationReport, ValidationDisposition,
    assert_no_execution_authority as assert_no_strategy_execution_authority,
    verify_strategy_validation_report,
)


@dataclass(frozen=True)
class AccountTradeRequest:
    """Typed proposed order inputs for the non-executing Account Survival gateway."""

    proposal: AccountTradeProposal
    sizing: PositionSizeRequest
    account_risk_cap_pct: float
    portfolio_remaining_risk: float
    emergency_lock_active: bool = False

    def validate(self, profile: AccountProfile) -> None:
        if not isinstance(self.proposal, AccountTradeProposal):
            raise AccountGuardError("account_trade_proposal_required")
        if not isinstance(self.sizing, PositionSizeRequest):
            raise AccountGuardError("account_position_size_request_required")
        self.sizing.validate()
        if self.proposal.account_id != profile.account_id:
            raise AccountGuardError("account_trade_request_identity_mismatch")
        if (not isinstance(self.proposal.order_id, str) or not self.proposal.order_id.strip()
                or not isinstance(self.proposal.instrument_id, str) or not self.proposal.instrument_id.strip()
                or self.proposal.side not in {"BUY", "SELL"}
                or not isinstance(self.proposal.correlation_group, str)
                or not self.proposal.correlation_group.strip()):
            raise AccountGuardError("account_trade_proposal_identity_invalid")
        if not isinstance(self.proposal.trigger_confirmed, bool) or not isinstance(self.proposal.source_data_valid, bool):
            raise AccountGuardError("account_trade_proposal_flags_invalid")
        for name in ("requested_volume", "stop_distance_price", "value_per_price_per_lot", "margin_per_lot"):
            value = getattr(self.proposal, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)) or value <= 0:
                raise AccountGuardError(f"account_trade_{name}_invalid")
        for name in ("transaction_cost_per_lot", "commission_per_lot", "swap_per_lot",
                     "spread_cost_per_lot", "slippage_cost_per_lot"):
            value = getattr(self.proposal, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)) or value < 0:
                raise AccountGuardError(f"account_trade_{name}_invalid")
        volume_steps = self.proposal.requested_volume / self.sizing.volume_step
        if (not math.isfinite(volume_steps)
                or self.proposal.requested_volume < self.sizing.minimum_volume
                or not math.isclose(volume_steps, round(volume_steps), rel_tol=1e-9, abs_tol=1e-9)):
            raise AccountGuardError("account_trade_volume_below_minimum_or_off_step")
        if not isinstance(self.account_risk_cap_pct, (int, float)) or isinstance(self.account_risk_cap_pct, bool) or not math.isfinite(float(self.account_risk_cap_pct)) or not 0 < self.account_risk_cap_pct <= 100:
            raise AccountGuardError("account_risk_cap_pct_invalid")
        if not isinstance(self.portfolio_remaining_risk, (int, float)) or isinstance(self.portfolio_remaining_risk, bool) or not math.isfinite(float(self.portfolio_remaining_risk)) or self.portfolio_remaining_risk < 0:
            raise AccountGuardError("portfolio_remaining_risk_invalid")
        if not isinstance(self.emergency_lock_active, bool):
            raise AccountGuardError("account_emergency_lock_flag_invalid")
        pairs = (
            ("stop_distance_price", self.proposal.stop_distance_price, self.sizing.stop_distance_price),
            ("value_per_price_per_lot", self.proposal.value_per_price_per_lot, self.sizing.value_per_price_per_lot),
            ("transaction_cost_per_lot", self.proposal.transaction_cost_per_lot, self.sizing.transaction_cost_per_lot),
            ("margin_per_lot", self.proposal.margin_per_lot, self.sizing.margin_per_lot),
            ("commission_per_lot", self.proposal.commission_per_lot, self.sizing.commission_per_lot),
            ("swap_per_lot", self.proposal.swap_per_lot, self.sizing.swap_per_lot),
            ("spread_cost_per_lot", self.proposal.spread_cost_per_lot, self.sizing.spread_cost_per_lot),
            ("slippage_cost_per_lot", self.proposal.slippage_cost_per_lot, self.sizing.slippage_cost_per_lot),
        )
        for name, proposal_value, sizing_value in pairs:
            if not math.isclose(float(proposal_value), float(sizing_value), rel_tol=1e-9, abs_tol=1e-12):
                raise AccountGuardError(f"account_trade_{name}_sizing_mismatch")


@dataclass(frozen=True)
class AccountRiskContext:
    """Caller-supplied account state with explicit provenance and evaluation time."""

    profile: AccountProfile
    snapshot: AccountSnapshot
    rules: AccountLimitPolicy | None
    positions: tuple[PositionRisk, ...]
    evaluation_time_utc: str
    source_ids: tuple[str, ...]
    evidence_ids: tuple[str, ...]
    dataset_hash: str
    max_snapshot_age_seconds: int = 30
    max_rules_age_days: int = 90
    source_revisions: tuple[tuple[str, int], ...] = ()
    source_health_states: tuple[tuple[str, str], ...] = ()
    source_validation_reasons: tuple[str, ...] = ()
    trade_request: AccountTradeRequest | None = None
    rules_source_ids: tuple[str, ...] = ()
    rules_source_revisions: tuple[tuple[str, int], ...] = ()
    rules_source_health_states: tuple[tuple[str, str], ...] = ()
    rules_source_validation_reasons: tuple[str, ...] = ()
    account_currency_valuation: AccountCurrencyValuationReport | None = None
    account_currency_risk_policy: AccountCurrencyRiskPolicy | None = None
    account_currency_source_ids: tuple[str, ...] = ()
    account_currency_evidence_ids: tuple[str, ...] = ()

    def validate(self) -> None:
        if not isinstance(self.profile, AccountProfile) or not isinstance(self.snapshot, AccountSnapshot):
            raise AccountGuardError("account_profile_and_snapshot_required")
        if self.rules is not None and not isinstance(self.rules, (AccountLimitPolicy, PropRuleSet)):
            raise AccountGuardError("account_rules_type_invalid")
        if (self.account_currency_valuation is not None
                and not isinstance(self.account_currency_valuation, AccountCurrencyValuationReport)):
            raise AccountGuardError("account_currency_valuation_type_invalid")
        if (self.account_currency_risk_policy is not None
                and not isinstance(self.account_currency_risk_policy, AccountCurrencyRiskPolicy)):
            raise AccountGuardError("account_currency_risk_policy_type_invalid")
        for name, values in (
            ("account_currency_source_ids", self.account_currency_source_ids),
            ("account_currency_evidence_ids", self.account_currency_evidence_ids),
        ):
            if (not isinstance(values, tuple)
                    or any(not isinstance(value, str) or not value.strip() for value in values)
                    or len(values) != len(set(values))):
                raise AccountGuardError(name + "_invalid")
        if self.account_currency_valuation is not None:
            if tuple(sorted(self.account_currency_source_ids)) != self.account_currency_valuation.source_ids:
                raise AccountGuardError("account_currency_source_provenance_mismatch")
            if tuple(sorted(self.account_currency_evidence_ids)) != self.account_currency_valuation.quote_ids:
                raise AccountGuardError("account_currency_quote_provenance_mismatch")
        if not isinstance(self.positions, tuple) or any(not isinstance(row, PositionRisk) for row in self.positions):
            raise AccountGuardError("account_positions_must_be_typed_tuple")
        for name, values in (("source_ids", self.source_ids), ("evidence_ids", self.evidence_ids)):
            if (not isinstance(values, tuple) or not values
                    or any(not isinstance(value, str) or not value.strip() for value in values)
                    or len(values) != len(set(values))):
                raise AccountGuardError(f"account_{name}_missing_or_invalid")
        if not isinstance(self.dataset_hash, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", self.dataset_hash):
            raise AccountGuardError("account_dataset_hash_must_be_sha256")
        if not isinstance(self.evaluation_time_utc, str) or not self.evaluation_time_utc.strip():
            raise AccountGuardError("account_evaluation_time_required")
        if (isinstance(self.max_snapshot_age_seconds, bool)
                or not isinstance(self.max_snapshot_age_seconds, int)
                or self.max_snapshot_age_seconds < 0):
            raise AccountGuardError("max_snapshot_age_seconds_invalid")
        if (isinstance(self.max_rules_age_days, bool)
                or not isinstance(self.max_rules_age_days, int)
                or self.max_rules_age_days < 0):
            raise AccountGuardError("max_rules_age_days_invalid")
        if not isinstance(self.source_revisions, tuple) or any(
            not isinstance(row, tuple) or len(row) != 2
            or not isinstance(row[0], str) or not row[0].strip()
            or isinstance(row[1], bool) or not isinstance(row[1], int) or row[1] < 1
            for row in self.source_revisions
        ):
            raise AccountGuardError("account_source_revisions_invalid")
        if len({row[0] for row in self.source_revisions}) != len(self.source_revisions):
            raise AccountGuardError("account_source_revisions_duplicate")
        if not isinstance(self.source_health_states, tuple) or any(
            not isinstance(row, tuple) or len(row) != 2
            or not isinstance(row[0], str) or not row[0].strip()
            or not isinstance(row[1], str) or not row[1].strip()
            for row in self.source_health_states
        ):
            raise AccountGuardError("account_source_health_states_invalid")
        if not isinstance(self.source_validation_reasons, tuple) or any(
            not isinstance(reason, str) or not reason.strip()
            for reason in self.source_validation_reasons
        ):
            raise AccountGuardError("account_source_validation_reasons_invalid")
        if self.trade_request is not None:
            if not isinstance(self.trade_request, AccountTradeRequest):
                raise AccountGuardError("account_trade_request_type_invalid")
            self.trade_request.validate(self.profile)
        if (not isinstance(self.rules_source_ids, tuple)
                or any(not isinstance(value, str) or not value.strip() for value in self.rules_source_ids)
                or len(self.rules_source_ids) != len(set(self.rules_source_ids))):
            raise AccountGuardError("prop_rules_source_ids_invalid")
        if not isinstance(self.rules_source_revisions, tuple) or any(
            not isinstance(row, tuple) or len(row) != 2
            or not isinstance(row[0], str) or not row[0].strip()
            or isinstance(row[1], bool) or not isinstance(row[1], int) or row[1] < 1
            for row in self.rules_source_revisions
        ):
            raise AccountGuardError("prop_rules_source_revisions_invalid")
        if not isinstance(self.rules_source_health_states, tuple) or any(
            not isinstance(row, tuple) or len(row) != 2
            or not isinstance(row[0], str) or not row[0].strip()
            or not isinstance(row[1], str) or not row[1].strip()
            for row in self.rules_source_health_states
        ):
            raise AccountGuardError("prop_rules_source_health_states_invalid")
        if not isinstance(self.rules_source_validation_reasons, tuple) or any(
            not isinstance(reason, str) or not reason.strip()
            for reason in self.rules_source_validation_reasons
        ):
            raise AccountGuardError("prop_rules_source_validation_reasons_invalid")


@dataclass(frozen=True)
class AccountRiskEvaluation:
    opportunity_id: str
    account_id: str | None
    twin: AccountTwin | None
    guard: GuardResult | None
    source_ids: tuple[str, ...]
    evidence_ids: tuple[str, ...]
    dataset_hash: str | None
    source_revisions: tuple[tuple[str, int], ...] = ()
    source_health_states: tuple[tuple[str, str], ...] = ()
    source_validation_reasons: tuple[str, ...] = ()
    permission_decision: PermissionDecision | None = None
    maximum_permitted_position_size: float | None = None
    rules_source_ids: tuple[str, ...] = ()
    rules_source_revisions: tuple[tuple[str, int], ...] = ()
    rules_source_health_states: tuple[tuple[str, str], ...] = ()
    rules_source_validation_reasons: tuple[str, ...] = ()
    account_type: str | None = None
    evaluation_time_utc: str | None = None
    max_snapshot_age_seconds: int | None = None
    account_currency_risk: AccountCurrencyRiskDecision | None = None


@dataclass(frozen=True)
class ResearchPipelineItem:
    opportunity_id: str
    scan_disposition: str
    gate_result: ResearchGateResult
    account_risk: AccountRiskEvaluation | None = None
    strategy_validation: StrategyValidationReport | None = None
    pre_trade_council: PreTradeCouncilEnvelope | None = None
    economic_event_gate: EconomicEventGateReport | None = None
    currency_exposure_risk: CurrencyExposureRiskDecision | None = None


@dataclass(frozen=True)
class ResearchPipelineReport:
    scan_report: OpportunityScanReport
    evaluations: tuple[ResearchPipelineItem, ...]
    human_approval_required: bool = True
    execution_allowed: bool = False


def _blocked(disposition: ResearchDisposition, reason: str) -> ResearchGateResult:
    return ResearchGateResult(disposition, (reason,))


def _evaluate_account_context(
    opportunity_id: str, context: object, *, require_trade_permission: bool = False,
    expected_instrument_id: str | None = None, expected_direction: str | None = None,
    require_rule_source_validation: bool = False,
    require_account_currency_risk: bool = False,
) -> tuple[AccountRiskEvaluation, ResearchGateResult | None]:
    if not isinstance(context, AccountRiskContext):
        return (AccountRiskEvaluation(opportunity_id, None, None, None, (), (), None),
                _blocked(ResearchDisposition.INSUFFICIENT_DATA, "account_risk_context_missing_or_invalid"))
    try:
        context.validate()
        account_currency_risk = None
        if require_account_currency_risk:
            if (context.account_currency_valuation is None
                    or context.account_currency_risk_policy is None):
                evaluation = AccountRiskEvaluation(
                    opportunity_id, context.profile.account_id, None, None,
                    context.source_ids, context.evidence_ids, context.dataset_hash,
                )
                return evaluation, _blocked(
                    ResearchDisposition.INSUFFICIENT_DATA,
                    "account_currency_valuation_or_policy_missing",
                )
            if (context.profile.base_currency != context.account_currency_valuation.account_currency
                    or context.profile.base_currency != context.account_currency_risk_policy.account_currency):
                evaluation = AccountRiskEvaluation(
                    opportunity_id, context.profile.account_id, None, None,
                    context.source_ids, context.evidence_ids, context.dataset_hash,
                )
                return evaluation, _blocked(
                    ResearchDisposition.INSUFFICIENT_DATA,
                    "account_currency_does_not_match_account_profile",
                )
            account_currency_risk = evaluate_account_currency_risk(
                context.account_currency_valuation, context.account_currency_risk_policy,
                evaluated_at_utc=context.evaluation_time_utc,
            )
            if account_currency_risk.status != "PASS":
                evaluation = AccountRiskEvaluation(
                    opportunity_id, context.profile.account_id, None, None,
                    context.source_ids, context.evidence_ids, context.dataset_hash,
                    account_currency_risk=account_currency_risk,
                )
                if account_currency_risk.status == "BLOCKED":
                    return evaluation, _blocked(
                        ResearchDisposition.BLOCKED_BY_RISK,
                        "account_currency_risk_blocked:" + ",".join(account_currency_risk.blockers),
                    )
                if account_currency_risk.status == "STALE":
                    return evaluation, _blocked(
                        ResearchDisposition.WAIT, "account_currency_valuation_stale",
                    )
                return evaluation, _blocked(
                    ResearchDisposition.INSUFFICIENT_DATA,
                    "account_currency_risk_not_pass:" + account_currency_risk.status,
                )
        if context.source_validation_reasons:
            evaluation = AccountRiskEvaluation(
                opportunity_id, context.profile.account_id, None, None,
                context.source_ids, context.evidence_ids, context.dataset_hash,
                context.source_revisions, context.source_health_states,
                context.source_validation_reasons,
                rules_source_ids=context.rules_source_ids,
                rules_source_revisions=context.rules_source_revisions,
                rules_source_health_states=context.rules_source_health_states,
                rules_source_validation_reasons=context.rules_source_validation_reasons,
                account_currency_risk=account_currency_risk,
            )
            return evaluation, _blocked(
                ResearchDisposition.INSUFFICIENT_DATA,
                "account_source_registry_or_health_gate_failed",
            )
        if require_rule_source_validation and context.profile.account_type is AccountType.PROP:
            if not isinstance(context.rules, PropRuleSet) or context.rules_source_validation_reasons or not context.rules_source_ids:
                evaluation = AccountRiskEvaluation(
                    opportunity_id, context.profile.account_id, None, None,
                    context.source_ids, context.evidence_ids, context.dataset_hash,
                    context.source_revisions, context.source_health_states,
                    context.source_validation_reasons,
                    rules_source_ids=context.rules_source_ids,
                    rules_source_revisions=context.rules_source_revisions,
                    rules_source_health_states=context.rules_source_health_states,
                    rules_source_validation_reasons=context.rules_source_validation_reasons,
                )
                return evaluation, _blocked(
                    ResearchDisposition.BLOCKED_BY_PROP_RULES,
                    "prop_rules_source_registry_or_health_gate_failed",
                )
        trade_request = context.trade_request
        if require_trade_permission and trade_request is None:
            return (AccountRiskEvaluation(
                opportunity_id, context.profile.account_id, None, None,
                context.source_ids, context.evidence_ids, context.dataset_hash,
                context.source_revisions, context.source_health_states,
            ), _blocked(ResearchDisposition.INSUFFICIENT_DATA, "account_trade_request_missing"))
        if require_trade_permission and (
            trade_request.proposal.order_id != opportunity_id
            or trade_request.proposal.instrument_id != expected_instrument_id
            or trade_request.proposal.side != expected_direction
        ):
            return (AccountRiskEvaluation(
                opportunity_id, context.profile.account_id, None, None,
                context.source_ids, context.evidence_ids, context.dataset_hash,
            ), _blocked(ResearchDisposition.INSUFFICIENT_DATA, "account_trade_request_not_pinned_to_opportunity"))
        sizing_options = {}
        if require_trade_permission:
            sizing_options = {
                "position_size_request": trade_request.sizing,
                "account_risk_cap_pct": trade_request.account_risk_cap_pct,
                "portfolio_remaining_risk": trade_request.portfolio_remaining_risk,
            }
        twin, guard = evaluate_account(
            context.profile, context.snapshot, rules=context.rules,
            positions=context.positions,
            max_snapshot_age_seconds=context.max_snapshot_age_seconds,
            evaluation_time_utc=context.evaluation_time_utc,
            max_rules_age_days=context.max_rules_age_days,
            **sizing_options,
        )
    except (AccountGuardError, TypeError, ValueError, OverflowError):
        return (AccountRiskEvaluation(
            opportunity_id, getattr(context.profile, "account_id", None),
            None, None, (), (), None,
        ), _blocked(ResearchDisposition.INSUFFICIENT_DATA, "account_survival_input_invalid"))
    evaluation = AccountRiskEvaluation(
        opportunity_id, context.profile.account_id, twin, guard,
        context.source_ids, context.evidence_ids, context.dataset_hash,
        context.source_revisions, context.source_health_states,
        context.source_validation_reasons,
        None, twin.maximum_permitted_position_size,
        context.rules_source_ids, context.rules_source_revisions,
        context.rules_source_health_states, context.rules_source_validation_reasons,
        context.profile.account_type.value, context.evaluation_time_utc,
        context.max_snapshot_age_seconds, account_currency_risk,
    )
    if guard.blockers or guard.compliance_status not in {"PASS", "PASS_VERIFIED_RULESET"}:
        reasons = tuple("account_guard:" + value for value in guard.blockers) or ("account_guard_not_pass",)
        return evaluation, ResearchGateResult(ResearchDisposition.BLOCKED_BY_RISK, reasons)
    if twin.account_survival_status != "HEALTHY":
        return evaluation, _blocked(ResearchDisposition.BLOCKED_BY_RISK, "account_survival_not_healthy")

    if require_trade_permission:
        gateway = TradePermissionGateway()
        if trade_request.emergency_lock_active:
            gateway.set_emergency_lock(context.profile.account_id, enabled=True)
        decision = gateway.evaluate(
            trade_request.proposal, profile=context.profile,
            snapshot=context.snapshot, guard=guard,
            maximum_volume=twin.maximum_permitted_position_size or 0.0,
            rules=context.rules, max_rules_age_days=context.max_rules_age_days,
        )
        evaluation = AccountRiskEvaluation(
            opportunity_id, context.profile.account_id, twin, guard,
            context.source_ids, context.evidence_ids, context.dataset_hash,
            context.source_revisions, context.source_health_states,
            context.source_validation_reasons,
            decision, twin.maximum_permitted_position_size,
            context.rules_source_ids, context.rules_source_revisions,
            context.rules_source_health_states, context.rules_source_validation_reasons,
            context.profile.account_type.value, context.evaluation_time_utc,
            context.max_snapshot_age_seconds, account_currency_risk,
        )
        if decision.status in {PermissionStatus.APPROVED, PermissionStatus.APPROVED_WITH_LIMITS}:
            return evaluation, None
        if decision.status in {PermissionStatus.BLOCKED, PermissionStatus.EMERGENCY_LOCK}:
            return evaluation, _blocked(ResearchDisposition.BLOCKED_BY_RISK, "account_trade_permission_blocked:" + decision.reason)
        if decision.status is PermissionStatus.RULE_UNVERIFIED:
            return evaluation, _blocked(ResearchDisposition.BLOCKED_BY_PROP_RULES, "account_trade_rules_unverified")
        if decision.status is PermissionStatus.WAIT:
            return evaluation, _blocked(ResearchDisposition.WAIT, "account_trade_permission_wait:" + decision.reason)
        return evaluation, _blocked(ResearchDisposition.INSUFFICIENT_DATA, "account_trade_permission_insufficient_data:" + decision.reason)

    return evaluation, None


def evaluate_research_pipeline(
    scan_report: OpportunityScanReport,
    opportunities: Iterable[Opportunity],
    *,
    fusion_by_opportunity_id: Mapping[str, FusionResult],
    research_packets_by_opportunity_id: Mapping[str, ResearchPacket],
    account_risk_contexts: Mapping[str, AccountRiskContext] | None = None,
    require_account_context: bool = False,
    require_trade_permission: bool = False,
    require_rule_source_validation: bool = False,
    require_account_currency_risk: bool = False,
    strategy_validation_reports: Mapping[str, StrategyValidationReport] | None = None,
    require_strategy_validation: bool = False,
    pre_trade_council_envelopes: Mapping[str, PreTradeCouncilEnvelope] | None = None,
    require_pre_trade_council: bool = False,
    economic_event_gates_by_opportunity_id: Mapping[str, EconomicEventGateReport] | None = None,
    require_economic_event_gate: bool = False,
    currency_exposure_reports_by_opportunity_id: Mapping[str, PortfolioCurrencyExposureReport] | None = None,
    currency_exposure_policies_by_opportunity_id: Mapping[str, CurrencyExposurePolicy] | None = None,
    currency_exposure_evaluated_at_utc: str | None = None,
    require_currency_exposure_gate: bool = False,
) -> ResearchPipelineReport:
    """Apply GFIMAC, Account Survival (when requested), then the financial gate.

    If account contexts are supplied, every MIEDS human-review candidate must
    have a valid context. Missing or blocked account state vetoes the candidate.
    The stricter IntegratedStore account pipeline always requires that context.
    """
    if not isinstance(scan_report, OpportunityScanReport):
        raise ValueError("mieds_scan_report_required")
    if not isinstance(fusion_by_opportunity_id, Mapping):
        raise ValueError("fusion_results_must_be_mapping")
    if not isinstance(research_packets_by_opportunity_id, Mapping):
        raise ValueError("research_packets_must_be_mapping")
    if account_risk_contexts is not None and not isinstance(account_risk_contexts, Mapping):
        raise ValueError("account_risk_contexts_must_be_mapping")
    if not isinstance(require_account_context, bool):
        raise ValueError("require_account_context_must_be_boolean")
    if require_account_context and account_risk_contexts is None:
        raise ValueError("account_risk_contexts_required")
    if not isinstance(require_trade_permission, bool):
        raise ValueError("require_trade_permission_must_be_boolean")
    if require_trade_permission and not require_account_context:
        raise ValueError("trade_permission_requires_account_context")
    if not isinstance(require_rule_source_validation, bool):
        raise ValueError("require_rule_source_validation_must_be_boolean")
    if require_rule_source_validation and not require_trade_permission:
        raise ValueError("rule_source_validation_requires_trade_permission")
    if not isinstance(require_account_currency_risk, bool):
        raise ValueError("require_account_currency_risk_must_be_boolean")
    if require_account_currency_risk and (
        not require_account_context or account_risk_contexts is None
    ):
        raise ValueError("account_currency_risk_requires_account_context")
    if strategy_validation_reports is not None and not isinstance(strategy_validation_reports, Mapping):
        raise ValueError("strategy_validation_reports_must_be_mapping")
    if not isinstance(require_strategy_validation, bool):
        raise ValueError("require_strategy_validation_must_be_boolean")
    if require_strategy_validation and strategy_validation_reports is None:
        raise ValueError("strategy_validation_reports_required")
    if pre_trade_council_envelopes is not None and not isinstance(pre_trade_council_envelopes, Mapping):
        raise ValueError("pre_trade_council_envelopes_must_be_mapping")
    if not isinstance(require_pre_trade_council, bool):
        raise ValueError("require_pre_trade_council_must_be_boolean")
    if require_pre_trade_council and pre_trade_council_envelopes is None:
        raise ValueError("pre_trade_council_envelopes_required")

    if economic_event_gates_by_opportunity_id is not None and not isinstance(economic_event_gates_by_opportunity_id, Mapping):
        raise ValueError("economic_event_gates_must_be_mapping")
    if not isinstance(require_economic_event_gate, bool):
        raise ValueError("require_economic_event_gate_must_be_boolean")
    if require_economic_event_gate and economic_event_gates_by_opportunity_id is None:
        raise ValueError("economic_event_gates_required")
    if currency_exposure_reports_by_opportunity_id is not None and not isinstance(currency_exposure_reports_by_opportunity_id, Mapping):
        raise ValueError("currency_exposure_reports_must_be_mapping")
    if currency_exposure_policies_by_opportunity_id is not None and not isinstance(currency_exposure_policies_by_opportunity_id, Mapping):
        raise ValueError("currency_exposure_policies_must_be_mapping")
    if not isinstance(require_currency_exposure_gate, bool):
        raise ValueError("require_currency_exposure_gate_must_be_boolean")
    if require_currency_exposure_gate and (
        currency_exposure_reports_by_opportunity_id is None
        or currency_exposure_policies_by_opportunity_id is None
        or not isinstance(currency_exposure_evaluated_at_utc, str)
        or not currency_exposure_evaluated_at_utc.strip()
    ):
        raise ValueError("currency_exposure_gate_inputs_required")

    by_id: dict[str, Opportunity] = {}
    for opportunity in opportunities:
        if not isinstance(opportunity, Opportunity):
            raise ValueError("opportunity_collection_contains_invalid_type")
        if not isinstance(opportunity.opportunity_id, str) or not opportunity.opportunity_id.strip():
            raise ValueError("opportunity_id_required")
        if opportunity.opportunity_id in by_id:
            raise ValueError("duplicate_opportunity_id")
        by_id[opportunity.opportunity_id] = opportunity

    evaluations: list[ResearchPipelineItem] = []
    for scanned in scan_report.best_opportunities:
        if scanned.disposition != "CANDIDATE_FOR_HUMAN_REVIEW":
            continue
        opportunity = by_id.get(scanned.opportunity_id)
        if opportunity is None:
            result = _blocked(ResearchDisposition.INSUFFICIENT_DATA, "scanned_opportunity_not_supplied")
            evaluations.append(ResearchPipelineItem(scanned.opportunity_id, scanned.disposition, result))
            continue

        economic_event_gate = (
            economic_event_gates_by_opportunity_id.get(scanned.opportunity_id)
            if economic_event_gates_by_opportunity_id is not None else None
        )
        economic_event_veto = None
        if require_economic_event_gate:
            if not isinstance(economic_event_gate, EconomicEventGateReport):
                economic_event_veto = _blocked(
                    ResearchDisposition.INSUFFICIENT_DATA, "economic_event_gate_missing_or_invalid",
                )
            elif (
                economic_event_gate.instrument_id != opportunity.instrument_id
                or not is_economic_event_gate_clear(economic_event_gate)
            ):
                economic_event_veto = _blocked(
                    ResearchDisposition.WAIT, "economic_event_gate_not_clear:" + economic_event_gate.disposition,
                )

        currency_exposure_risk = None
        currency_exposure_veto = None
        if require_currency_exposure_gate:
            exposure_report = currency_exposure_reports_by_opportunity_id.get(scanned.opportunity_id)
            exposure_policy = currency_exposure_policies_by_opportunity_id.get(scanned.opportunity_id)
            if not isinstance(exposure_report, PortfolioCurrencyExposureReport) or not isinstance(exposure_policy, CurrencyExposurePolicy):
                currency_exposure_veto = _blocked(
                    ResearchDisposition.INSUFFICIENT_DATA,
                    "currency_exposure_report_or_policy_missing",
                )
            else:
                try:
                    currency_exposure_risk = evaluate_currency_exposure_policy(
                        exposure_report, exposure_policy,
                        evaluated_at_utc=currency_exposure_evaluated_at_utc,
                    )
                except (CurrencyRiskPolicyError, TypeError, ValueError, OverflowError):
                    currency_exposure_veto = _blocked(
                        ResearchDisposition.INSUFFICIENT_DATA,
                        "currency_exposure_gate_input_invalid",
                    )
                else:
                    if currency_exposure_risk.status == "BLOCKED":
                        currency_exposure_veto = _blocked(
                            ResearchDisposition.BLOCKED_BY_RISK,
                            "currency_exposure_limit_blocked:" + ",".join(currency_exposure_risk.blockers),
                        )
                    elif currency_exposure_risk.status == "STALE":
                        currency_exposure_veto = _blocked(
                            ResearchDisposition.WAIT, "currency_exposure_report_stale",
                        )
                    elif currency_exposure_risk.status != "PASS":
                        currency_exposure_veto = _blocked(
                            ResearchDisposition.INSUFFICIENT_DATA,
                            "currency_exposure_gate_not_pass:" + currency_exposure_risk.status,
                        )

        account_evaluation = None
        account_veto = None
        if require_account_context or account_risk_contexts is not None:
            context = account_risk_contexts.get(scanned.opportunity_id) if account_risk_contexts is not None else None
            account_evaluation, account_veto = _evaluate_account_context(
                scanned.opportunity_id, context,
                require_trade_permission=require_trade_permission,
                require_rule_source_validation=require_rule_source_validation,
                require_account_currency_risk=require_account_currency_risk,
                expected_instrument_id=opportunity.instrument_id,
                expected_direction=opportunity.direction,
            )

        strategy_validation = None
        strategy_veto = None
        if not require_strategy_validation:
            strategy_veto = _blocked(
                ResearchDisposition.INSUFFICIENT_DATA,
                "strategy_validation_gate_not_enabled",
            )
        if require_strategy_validation:
            strategy_validation = strategy_validation_reports.get(scanned.opportunity_id)
            if not isinstance(strategy_validation, StrategyValidationReport):
                strategy_veto = _blocked(
                    ResearchDisposition.INSUFFICIENT_DATA, "strategy_validation_report_missing",
                )
            else:
                assert_no_strategy_execution_authority(strategy_validation)
                if not verify_strategy_validation_report(strategy_validation):
                    strategy_veto = _blocked(
                        ResearchDisposition.INSUFFICIENT_DATA,
                        "strategy_validation_report_integrity_invalid",
                    )
                elif strategy_validation.disposition is not ValidationDisposition.PASS_FOR_HUMAN_REVIEW:
                    mapped = (
                        ResearchDisposition.INSUFFICIENT_DATA
                        if strategy_validation.disposition in (
                            ValidationDisposition.INSUFFICIENT_DATA,
                            ValidationDisposition.BLOCKED_LEAKAGE,
                        ) else ResearchDisposition.REJECT
                    )
                    strategy_veto = _blocked(mapped, "strategy_validation_not_pass")
                elif (
                    strategy_validation.strategy_id != opportunity.strategy_id
                    or strategy_validation.instrument_id != opportunity.instrument_id
                    or strategy_validation.as_of_utc != opportunity.as_of_utc
                ):
                    strategy_veto = _blocked(
                        ResearchDisposition.INSUFFICIENT_DATA,
                        "strategy_validation_identity_or_asof_mismatch",
                    )

        pre_trade_council = None
        council_veto = None
        if not require_pre_trade_council:
            council_veto = _blocked(
                ResearchDisposition.INSUFFICIENT_DATA,
                "pre_trade_council_gate_not_enabled",
            )
        if require_pre_trade_council:
            pre_trade_council = pre_trade_council_envelopes.get(scanned.opportunity_id)
            if not isinstance(pre_trade_council, PreTradeCouncilEnvelope):
                council_veto = _blocked(
                    ResearchDisposition.INSUFFICIENT_DATA, "pre_trade_council_envelope_missing",
                )
            elif not verify_pre_trade_council_envelope(pre_trade_council):
                council_veto = _blocked(
                    ResearchDisposition.INSUFFICIENT_DATA, "pre_trade_council_envelope_integrity_invalid",
                )
            elif pre_trade_council.result.status is not CouncilStatus.READY_FOR_HUMAN_REVIEW:
                mapped = (
                    ResearchDisposition.BLOCKED_BY_RISK
                    if pre_trade_council.result.status is CouncilStatus.BLOCKED_BY_RISK
                    else ResearchDisposition.WAIT
                    if pre_trade_council.result.status is CouncilStatus.WAIT
                    else ResearchDisposition.REJECT
                )
                council_veto = _blocked(mapped, "pre_trade_council_not_ready_for_human_review")

        if economic_event_veto is not None:
            result = economic_event_veto
        elif currency_exposure_veto is not None:
            result = currency_exposure_veto
        elif account_veto is not None:
            result = account_veto
        elif strategy_veto is not None:
            result = strategy_veto
        elif council_veto is not None:
            result = council_veto
        else:
            fusion = fusion_by_opportunity_id.get(scanned.opportunity_id)
            packet = research_packets_by_opportunity_id.get(scanned.opportunity_id)
            if not isinstance(fusion, FusionResult):
                result = _blocked(ResearchDisposition.INSUFFICIENT_DATA, "gfimac_fusion_result_missing")
            elif fusion.conflicts or fusion.status == "CONFLICTED":
                result = _blocked(ResearchDisposition.CONFLICTED_NO_TRADE, "gfimac_material_conflict")
            elif (fusion.status != "VALID" or not fusion.accepted_record_ids
                  or fusion.warning_record_ids or fusion.rejected_record_ids):
                result = _blocked(ResearchDisposition.INSUFFICIENT_DATA, "gfimac_evidence_not_clean_and_complete")
            elif not isinstance(packet, ResearchPacket):
                result = _blocked(ResearchDisposition.INSUFFICIENT_DATA, "research_packet_missing")
            else:
                evidence = opportunity.supporting_evidence + opportunity.contradictory_evidence
                evidence_shape_valid = all(
                    isinstance(row.evidence_id, str) and row.evidence_id.strip()
                    and isinstance(row.source_ids, tuple)
                    and all(isinstance(source_id, str) and source_id.strip() for source_id in row.source_ids)
                    for row in evidence
                )
                expected_sources = tuple(sorted({
                    source_id for row in evidence for source_id in row.source_ids
                })) if evidence_shape_valid else ()
                expected_evidence = tuple(sorted({row.evidence_id for row in evidence})) if evidence_shape_valid else ()
                packet_sources_valid = (
                    isinstance(packet.source_ids, tuple)
                    and all(isinstance(value, str) and value.strip() for value in packet.source_ids)
                )
                packet_evidence_valid = (
                    isinstance(packet.evidence_ids, tuple)
                    and all(isinstance(value, str) and value.strip() for value in packet.evidence_ids)
                )
                packet_identity_matches = (
                    evidence_shape_valid and packet_sources_valid and packet_evidence_valid
                    and packet.instrument_id == opportunity.instrument_id
                    and packet.timeframe == opportunity.entry_timeframe
                    and packet.as_of_utc == opportunity.as_of_utc
                    and tuple(sorted(set(packet.source_ids))) == expected_sources
                    and len(packet.source_ids) == len(set(packet.source_ids))
                    and tuple(sorted(set(packet.evidence_ids))) == expected_evidence
                    and len(packet.evidence_ids) == len(set(packet.evidence_ids))
                    and packet.dataset_hash == fusion.evidence_hash
                )
                if not packet_identity_matches:
                    result = _blocked(ResearchDisposition.INSUFFICIENT_DATA, "research_packet_not_pinned_to_opportunity_evidence")
                elif require_strategy_validation and (
                    packet.strategy_validation != "PASS"
                    or packet.strategy_validation_hash != strategy_validation.report_hash
                ):
                    result = _blocked(
                        ResearchDisposition.INSUFFICIENT_DATA,
                        "research_packet_not_pinned_to_strategy_validation_report",
                    )
                elif require_pre_trade_council and (
                    packet.pre_trade_council_hash != pre_trade_council.report_hash
                    or pre_trade_council.proposal.proposal_id != opportunity.opportunity_id
                    or pre_trade_council.proposal.instrument_id != opportunity.instrument_id
                    or pre_trade_council.proposal.timeframe != opportunity.entry_timeframe
                    or pre_trade_council.proposal.as_of_utc != opportunity.as_of_utc
                    or pre_trade_council.proposal.dataset_hash != fusion.evidence_hash
                    or getattr(pre_trade_council.proposal.side, "value", None) != opportunity.direction
                    or not isinstance(pre_trade_council.proposal.source_ids, tuple)
                    or not isinstance(pre_trade_council.proposal.evidence_ids, tuple)
                    or any(not isinstance(value, str) or not value.strip()
                           for value in pre_trade_council.proposal.source_ids)
                    or any(not isinstance(value, str) or not value.strip()
                           for value in pre_trade_council.proposal.evidence_ids)
                    or tuple(sorted(set(pre_trade_council.proposal.source_ids))) != expected_sources
                    or tuple(sorted(set(pre_trade_council.proposal.evidence_ids))) != expected_evidence
                    or len(pre_trade_council.proposal.source_ids) != len(set(pre_trade_council.proposal.source_ids))
                    or len(pre_trade_council.proposal.evidence_ids) != len(set(pre_trade_council.proposal.evidence_ids))
                ):
                    result = _blocked(
                        ResearchDisposition.INSUFFICIENT_DATA,
                        "pre_trade_council_not_pinned_to_opportunity_evidence",
                    )
                else:
                    result = evaluate_research_gate(packet)

        assert_no_execution_authority(result)
        evaluations.append(ResearchPipelineItem(
            scanned.opportunity_id, scanned.disposition, result,
            account_evaluation, strategy_validation, pre_trade_council, economic_event_gate,
            currency_exposure_risk,
        ))

    report = ResearchPipelineReport(scan_report, tuple(evaluations))
    if report.execution_allowed or not report.human_approval_required:
        raise ValueError("research_pipeline_execution_authority_invariant_failed")
    return report
