"""Deterministic, fail-closed selector over independently validated strategies.

This module only nominates a research candidate for human review. It does not
create a signal, probability estimate, position size, or execution permission.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import math
import re
from typing import Iterable

from mgx.account_survival import GuardResult
from mgx.strategy_validation import StrategyValidationReport, ValidationDisposition


class StrategySelectorError(ValueError):
    """Invalid selection context or candidate."""


@dataclass(frozen=True)
class StrategyCandidate:
    strategy_id: str
    version_hash: str
    instrument_id: str
    supported_regimes: tuple[str, ...]
    validation_report: StrategyValidationReport
    account_guard: GuardResult
    required_risk_pct: float


@dataclass(frozen=True)
class StrategySelectionReport:
    status: str
    selected_candidate_id: str | None
    ranked_candidate_ids: tuple[str, ...]
    rejected_candidates: tuple[tuple[str, tuple[str, ...]], ...]
    human_approval_required: bool = True
    execution_allowed: bool = False
    is_trade_signal: bool = False


def _utc(value: str, name: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise StrategySelectorError(f"{name}_required")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise StrategySelectorError(f"{name}_invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise StrategySelectorError(f"{name}_must_be_utc")
    return parsed.astimezone(timezone.utc)


def _finite(name: str, value: object, *, minimum: float | None = None,
            positive: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise StrategySelectorError(f"{name}_must_be_finite_number")
    number = float(value)
    if not math.isfinite(number):
        raise StrategySelectorError(f"{name}_must_be_finite_number")
    if (minimum is not None and number < minimum) or (positive and number <= 0):
        raise StrategySelectorError(f"{name}_out_of_range")
    return number


def _candidate_id(candidate: StrategyCandidate) -> str:
    return f"{candidate.strategy_id}:{candidate.version_hash}"


def _evaluate_candidate(
    candidate: StrategyCandidate, *, instrument_id: str, regime_id: str,
    cutoff: datetime, available_risk_pct: float,
) -> tuple[str, ...]:
    reasons: list[str] = []
    if not isinstance(candidate, StrategyCandidate):
        return ("candidate_type_invalid",)
    if not isinstance(candidate.strategy_id, str) or not candidate.strategy_id.strip():
        reasons.append("strategy_id_missing")
    if not isinstance(candidate.version_hash, str) or re.fullmatch(r"[0-9a-f]{64}", candidate.version_hash) is None:
        reasons.append("strategy_version_hash_invalid")
    if candidate.instrument_id != instrument_id:
        reasons.append("instrument_mismatch")
    if (not isinstance(candidate.supported_regimes, tuple)
            or not candidate.supported_regimes
            or any(not isinstance(value, str) or not value.strip() for value in candidate.supported_regimes)
            or len(set(candidate.supported_regimes)) != len(candidate.supported_regimes)):
        reasons.append("supported_regimes_invalid")
    elif regime_id not in candidate.supported_regimes:
        reasons.append("regime_not_supported")

    report = candidate.validation_report
    if not isinstance(report, StrategyValidationReport):
        reasons.append("typed_strategy_validation_report_required")
    else:
        if report.strategy_id != candidate.strategy_id:
            reasons.append("validation_strategy_mismatch")
        if report.strategy_version_hash != candidate.version_hash:
            reasons.append("validation_version_mismatch")
        if report.instrument_id != instrument_id:
            reasons.append("validation_instrument_mismatch")
        try:
            report_time = _utc(report.as_of_utc, "validation_as_of_utc")
            if report_time > cutoff:
                reasons.append("validation_report_from_future")
        except StrategySelectorError:
            reasons.append("validation_timestamp_invalid")
        if report.disposition is not ValidationDisposition.PASS_FOR_HUMAN_REVIEW:
            reasons.append("strategy_not_validated_for_human_review")
        if report.human_approval_required is not True or report.execution_allowed is not False:
            reasons.append("validation_execution_boundary_invalid")
        if not isinstance(report.reasons, tuple) or report.reasons:
            reasons.append("validation_report_has_reasons_or_invalid_reason_list")
        if isinstance(report.fold_count, bool) or not isinstance(report.fold_count, int) or report.fold_count < 1:
            reasons.append("validation_fold_count_invalid")
        for field_name in ("dataset_ids", "source_ids", "evidence_ids"):
            values = getattr(report, field_name)
            if (not isinstance(values, tuple) or not values
                    or any(not isinstance(value, str) or not value.strip() for value in values)
                    or len(values) != len(set(values))):
                reasons.append(f"validation_{field_name}_invalid")
        if re.fullmatch(r"[0-9a-f]{64}", str(report.report_hash)) is None:
            reasons.append("validation_report_hash_invalid")
        if re.fullmatch(r"[0-9a-f]{64}", str(report.dataset_manifest_hash)) is None:
            reasons.append("validation_dataset_manifest_hash_invalid")
        metrics = report.frozen_holdout_metrics
        if not isinstance(metrics, dict):
            reasons.append("frozen_holdout_metrics_missing")
        else:
            try:
                expectancy = _finite("holdout_expectancy", metrics.get("expectancy"))
                profit_factor = _finite("holdout_profit_factor", metrics.get("profit_factor"), minimum=0)
                drawdown = _finite("holdout_max_drawdown_pct", metrics.get("max_drawdown_pct"), minimum=0)
                trade_count = metrics.get("trade_count")
                if isinstance(trade_count, bool) or not isinstance(trade_count, int) or trade_count < 1:
                    reasons.append("holdout_trade_count_invalid")
                if expectancy <= 0:
                    reasons.append("holdout_expectancy_not_positive")
                if profit_factor <= 0:
                    reasons.append("holdout_profit_factor_not_positive")
                if drawdown > 100:
                    reasons.append("holdout_drawdown_out_of_range")
            except StrategySelectorError as exc:
                reasons.append(str(exc))

    guard = candidate.account_guard
    if not isinstance(guard, GuardResult):
        reasons.append("typed_account_guard_required")
    else:
        if (not isinstance(guard.compliance_status, str)
                or guard.compliance_status not in {"PASS", "PASS_VERIFIED_RULESET"}):
            reasons.append("account_or_prop_compliance_not_passed")
        if (not isinstance(guard.blockers, tuple)
                or any(not isinstance(item, str) or not item.strip() for item in guard.blockers)):
            reasons.append("account_guard_blockers_invalid")
        elif guard.blockers:
            reasons.append("account_guard_has_blockers")
    try:
        required_risk = _finite("required_risk_pct", candidate.required_risk_pct, positive=True)
        if required_risk > 100:
            reasons.append("required_risk_pct_over_100")
        if required_risk > available_risk_pct:
            reasons.append("candidate_risk_exceeds_available_budget")
    except StrategySelectorError as exc:
        reasons.append(str(exc))
    return tuple(sorted(set(reasons)))


def select_strategy_for_review(
    candidates: Iterable[StrategyCandidate], *,
    instrument_id: str, regime_id: str, as_of_utc: str,
    available_risk_pct: float,
) -> StrategySelectionReport:
    """Rank only validated, regime-compatible, account-compliant candidates.

    Ranking uses frozen-holdout expectancy, then profit factor, then lower
    drawdown. It is a descriptive ordering, not a forecast or probability.
    """
    if not isinstance(instrument_id, str) or not instrument_id.strip():
        raise StrategySelectorError("instrument_id_required")
    if not isinstance(regime_id, str) or not regime_id.strip():
        raise StrategySelectorError("regime_id_required")
    cutoff = _utc(as_of_utc, "as_of_utc")
    risk_budget = _finite("available_risk_pct", available_risk_pct, minimum=0)
    if risk_budget > 100:
        raise StrategySelectorError("available_risk_pct_over_100")
    rows = tuple(candidates)
    if any(not isinstance(row, StrategyCandidate) for row in rows):
        raise StrategySelectorError("candidates_must_be_typed_strategy_candidates")
    ids = [_candidate_id(row) for row in rows]
    if len(ids) != len(set(ids)):
        raise StrategySelectorError("duplicate_strategy_candidate")
    eligible: list[tuple[StrategyCandidate, float, float, float]] = []
    rejected: list[tuple[str, tuple[str, ...]]] = []
    for candidate in rows:
        reasons = _evaluate_candidate(
            candidate, instrument_id=instrument_id, regime_id=regime_id,
            cutoff=cutoff, available_risk_pct=risk_budget,
        )
        if reasons:
            rejected.append((_candidate_id(candidate), reasons))
            continue
        metrics = candidate.validation_report.frozen_holdout_metrics
        eligible.append((
            candidate, float(metrics["expectancy"]),
            float(metrics["profit_factor"]), float(metrics["max_drawdown_pct"]),
        ))
    eligible.sort(key=lambda row: (-row[1], -row[2], row[3], row[0].strategy_id, row[0].version_hash))
    ranked = tuple(_candidate_id(row[0]) for row in eligible)
    selected = ranked[0] if ranked else None
    return StrategySelectionReport(
        status="SELECTED_FOR_HUMAN_REVIEW" if selected else "NO_VALIDATED_CANDIDATE",
        selected_candidate_id=selected,
        ranked_candidate_ids=ranked,
        rejected_candidates=tuple(sorted(rejected)),
    )
