"""Offline walk-forward and frozen-holdout strategy validation.

The module consumes caller-supplied historical trade outcomes. It does not
create strategies, fetch prices, simulate fills, or authorize trading.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
import hashlib
import json
import math
from statistics import mean
from typing import Iterable


class StrategyValidationError(ValueError):
    """Invalid or temporally unsafe strategy-validation input."""


class ValidationDisposition(str, Enum):
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"
    BLOCKED_LEAKAGE = "BLOCKED_LEAKAGE"
    REJECT = "REJECT"
    PASS_FOR_HUMAN_REVIEW = "PASS_FOR_HUMAN_REVIEW"


@dataclass(frozen=True)
class StrategyTradeResult:
    trade_id: str
    strategy_id: str
    instrument_id: str
    side: str
    entry_time_utc: str
    exit_time_utc: str
    feature_as_of_utc: str
    pnl_currency: str
    gross_pnl: float
    spread_cost: float
    commission_cost: float
    swap_cost: float
    funding_cost: float
    slippage_cost: float
    market_impact_cost: float
    dataset_id: str
    dataset_hash: str
    source_ids: tuple[str, ...]
    evidence_ids: tuple[str, ...]

    @property
    def total_cost(self) -> float:
        return (self.spread_cost + self.commission_cost + self.swap_cost
                + self.funding_cost + self.slippage_cost + self.market_impact_cost)

    @property
    def net_pnl(self) -> float:
        return self.gross_pnl - self.total_cost


@dataclass(frozen=True)
class WalkForwardFold:
    fold_id: str
    training: tuple[StrategyTradeResult, ...]
    validation: tuple[StrategyTradeResult, ...]
    out_of_sample: tuple[StrategyTradeResult, ...]


@dataclass(frozen=True)
class ValidationPolicy:
    minimum_folds: int
    minimum_training_trades: int
    minimum_validation_trades: int
    minimum_oos_trades_per_fold: int
    minimum_holdout_trades: int
    base_currency: str
    initial_equity: float
    maximum_drawdown_pct: float
    minimum_profit_factor: float
    minimum_expectancy: float
    trials_tested: int = 1
    require_frozen_holdout: bool = True

    def validate(self) -> None:
        for name in (
            "minimum_folds", "minimum_training_trades", "minimum_validation_trades",
            "minimum_oos_trades_per_fold", "minimum_holdout_trades", "trials_tested",
        ):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise StrategyValidationError(f"{name}_must_be_positive_integer")
        if not isinstance(self.base_currency, str) or len(self.base_currency) != 3 or not self.base_currency.isalpha():
            raise StrategyValidationError("base_currency_must_be_three_letter_code")
        _number("initial_equity", self.initial_equity, positive=True)
        drawdown = _number("maximum_drawdown_pct", self.maximum_drawdown_pct, minimum=0)
        if drawdown > 100:
            raise StrategyValidationError("maximum_drawdown_pct_over_100")
        _number("minimum_profit_factor", self.minimum_profit_factor, minimum=0)
        _number("minimum_expectancy", self.minimum_expectancy, minimum=0)
        if not isinstance(self.require_frozen_holdout, bool):
            raise StrategyValidationError("require_frozen_holdout_must_be_boolean")


@dataclass(frozen=True)
class StrategyValidationReport:
    strategy_id: str
    strategy_version_hash: str
    instrument_id: str
    as_of_utc: str
    disposition: ValidationDisposition
    reasons: tuple[str, ...]
    fold_count: int
    out_of_sample_metrics: tuple[dict, ...]
    frozen_holdout_metrics: dict | None
    dataset_ids: tuple[str, ...]
    source_ids: tuple[str, ...]
    evidence_ids: tuple[str, ...]
    dataset_manifest_hash: str
    report_hash: str
    human_approval_required: bool = True
    execution_allowed: bool = False


def _utc(value: str, name: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise StrategyValidationError(f"{name}_required")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise StrategyValidationError(f"{name}_invalid_iso8601") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise StrategyValidationError(f"{name}_must_be_utc")
    return parsed.astimezone(timezone.utc)


def _number(name: str, value: float, *, minimum: float | None = None,
            positive: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        raise StrategyValidationError(f"{name}_must_be_finite_number")
    number = float(value)
    if (minimum is not None and number < minimum) or (positive and number <= 0):
        raise StrategyValidationError(f"{name}_out_of_range")
    return number


def _validate_trade(row: StrategyTradeResult, *, strategy_id: str,
                    instrument_id: str, base_currency: str) -> None:
    if not isinstance(row, StrategyTradeResult):
        raise StrategyValidationError("trade_result_type_invalid")
    for name in ("trade_id", "strategy_id", "instrument_id", "dataset_id"):
        value = getattr(row, name)
        if not isinstance(value, str) or not value.strip():
            raise StrategyValidationError(f"{name}_required")
    if row.strategy_id != strategy_id or row.instrument_id != instrument_id:
        raise StrategyValidationError("trade_strategy_or_instrument_mismatch")
    if row.side not in {"BUY", "SELL"}:
        raise StrategyValidationError("trade_side_invalid")
    if not isinstance(row.pnl_currency, str) or row.pnl_currency.upper() != base_currency.upper():
        raise StrategyValidationError("trade_pnl_currency_mismatch")
    entry = _utc(row.entry_time_utc, "entry_time_utc")
    exit_time = _utc(row.exit_time_utc, "exit_time_utc")
    feature_time = _utc(row.feature_as_of_utc, "feature_as_of_utc")
    if exit_time < entry:
        raise StrategyValidationError("trade_exit_precedes_entry")
    if feature_time > entry:
        raise StrategyValidationError("lookahead_feature_timestamp_after_entry")
    if not isinstance(row.dataset_hash, str) or len(row.dataset_hash) != 64:
        raise StrategyValidationError("dataset_hash_must_be_sha256")
    try:
        int(row.dataset_hash, 16)
    except ValueError as exc:
        raise StrategyValidationError("dataset_hash_must_be_sha256") from exc
    for name in ("gross_pnl",):
        _number(name, getattr(row, name))
    for name in ("spread_cost", "commission_cost", "swap_cost", "funding_cost",
                 "slippage_cost", "market_impact_cost"):
        _number(name, getattr(row, name), minimum=0)
    if not math.isfinite(row.total_cost) or not math.isfinite(row.net_pnl):
        raise StrategyValidationError("trade_net_pnl_or_total_cost_overflow")
    for name, values in (("source_ids", row.source_ids), ("evidence_ids", row.evidence_ids)):
        if (not isinstance(values, tuple) or not values
                or any(not isinstance(value, str) or not value.strip() for value in values)
                or len(values) != len(set(values))):
            raise StrategyValidationError(f"{name}_missing_or_invalid")


def _metrics(rows: tuple[StrategyTradeResult, ...], initial_equity: float) -> dict:
    ordered = sorted(rows, key=lambda row: (_utc(row.exit_time_utc, "exit_time_utc"), row.trade_id))
    net = [row.net_pnl for row in ordered]
    net_profit = sum(net)
    gains = sum(value for value in net if value > 0)
    losses = abs(sum(value for value in net if value < 0))
    if not all(math.isfinite(value) for value in (net_profit, gains, losses)):
        raise StrategyValidationError("aggregate_strategy_metrics_overflow")
    equity = initial_equity
    peak = initial_equity
    max_drawdown = 0.0
    for value in net:
        equity += value
        if not math.isfinite(equity):
            raise StrategyValidationError("strategy_equity_curve_overflow")
        peak = max(peak, equity)
        max_drawdown = max(max_drawdown, peak - equity)
    return {
        "trade_count": len(ordered),
        "net_profit": round(net_profit, 8),
        "expectancy": round(mean(net), 8) if net else None,
        "win_rate_percent": round(sum(value > 0 for value in net) / len(net) * 100, 6) if net else None,
        "profit_factor": round(gains / losses, 8) if losses > 0 else None,
        "gross_profit": round(gains, 8),
        "gross_loss": round(losses, 8),
        "max_drawdown_amount": round(max_drawdown, 8),
        "max_drawdown_pct": round(max_drawdown / initial_equity * 100, 8),
        "total_cost": round(sum(row.total_cost for row in ordered), 8),
    }


def _report_hash(payload: dict) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def validate_strategy(
    *, strategy_id: str, strategy_version_hash: str, instrument_id: str,
    as_of_utc: str, folds: Iterable[WalkForwardFold],
    frozen_holdout: Iterable[StrategyTradeResult], holdout_frozen: bool,
    policy: ValidationPolicy,
) -> StrategyValidationReport:
    """Validate chronological walk-forward folds and one untouched holdout.

    Training/validation results are used for selection only; reported
    performance comes from each fold's out-of-sample segment and the frozen
    holdout. Multiple-testing correction is intentionally not claimed.
    """
    if not isinstance(policy, ValidationPolicy):
        raise StrategyValidationError("validation_policy_required")
    policy.validate()
    if not isinstance(strategy_id, str) or not strategy_id.strip():
        raise StrategyValidationError("strategy_id_required")
    if not isinstance(instrument_id, str) or not instrument_id.strip():
        raise StrategyValidationError("instrument_id_required")
    if not isinstance(strategy_version_hash, str) or len(strategy_version_hash) != 64:
        raise StrategyValidationError("strategy_version_hash_must_be_sha256")
    try:
        int(strategy_version_hash, 16)
    except ValueError as exc:
        raise StrategyValidationError("strategy_version_hash_must_be_sha256") from exc
    as_of = _utc(as_of_utc, "as_of_utc")
    if not isinstance(holdout_frozen, bool):
        raise StrategyValidationError("holdout_frozen_must_be_boolean")

    fold_rows = tuple(folds)
    holdout_rows = tuple(frozen_holdout)
    reasons: list[str] = []
    if len(fold_rows) < policy.minimum_folds:
        reasons.append("walk_forward_fold_count_below_policy")
    if policy.require_frozen_holdout and not holdout_frozen:
        reasons.append("frozen_holdout_not_confirmed")
    if policy.trials_tested > 1:
        reasons.append("multiple_testing_correction_not_implemented")

    if any(not isinstance(fold, WalkForwardFold) for fold in fold_rows):
        raise StrategyValidationError("walk_forward_fold_type_invalid")
    fold_ids = [fold.fold_id for fold in fold_rows]
    if any(not isinstance(value, str) or not value.strip() for value in fold_ids) or len(fold_ids) != len(set(fold_ids)):
        raise StrategyValidationError("fold_ids_missing_or_duplicate")

    oos_rows: list[tuple[StrategyTradeResult, ...]] = []
    all_rows: list[StrategyTradeResult] = list(holdout_rows)
    previous_oos_end = None
    for fold in fold_rows:
        segments_valid = True
        for segment_name, segment in (
            ("training", fold.training), ("validation", fold.validation),
            ("out_of_sample", fold.out_of_sample),
        ):
            if not isinstance(segment, tuple) or not segment:
                reasons.append(f"{fold.fold_id}:{segment_name}_segment_missing")
                segments_valid = False
                continue
            for row in segment:
                _validate_trade(row, strategy_id=strategy_id,
                                instrument_id=instrument_id, base_currency=policy.base_currency)
        if not segments_valid:
            continue
        train_ids = {row.trade_id for row in fold.training}
        validation_ids = {row.trade_id for row in fold.validation}
        oos_ids = {row.trade_id for row in fold.out_of_sample}
        if len(train_ids) != len(fold.training) or len(validation_ids) != len(fold.validation) or len(oos_ids) != len(fold.out_of_sample):
            raise StrategyValidationError("duplicate_trade_id_within_fold_segment")
        if train_ids & validation_ids or train_ids & oos_ids or validation_ids & oos_ids:
            raise StrategyValidationError("trade_reused_across_fold_segments")
        train_end = max(_utc(row.exit_time_utc, "exit_time_utc") for row in fold.training)
        validation_start = min(_utc(row.entry_time_utc, "entry_time_utc") for row in fold.validation)
        validation_end = max(_utc(row.exit_time_utc, "exit_time_utc") for row in fold.validation)
        oos_start = min(_utc(row.entry_time_utc, "entry_time_utc") for row in fold.out_of_sample)
        oos_end = max(_utc(row.exit_time_utc, "exit_time_utc") for row in fold.out_of_sample)
        if train_end >= validation_start or validation_end >= oos_start:
            raise StrategyValidationError("walk_forward_segments_not_strictly_chronological")
        if previous_oos_end is not None and previous_oos_end >= oos_start:
            raise StrategyValidationError("out_of_sample_windows_overlap_or_reorder")
        previous_oos_end = oos_end
        if len(fold.training) < policy.minimum_training_trades:
            reasons.append(f"{fold.fold_id}:training_sample_below_policy")
        if len(fold.validation) < policy.minimum_validation_trades:
            reasons.append(f"{fold.fold_id}:validation_sample_below_policy")
        if len(fold.out_of_sample) < policy.minimum_oos_trades_per_fold:
            reasons.append(f"{fold.fold_id}:out_of_sample_sample_below_policy")
        oos_rows.append(fold.out_of_sample)
        all_rows.extend(fold.training + fold.validation + fold.out_of_sample)

    holdout_ids = [row.trade_id for row in holdout_rows]
    if len(holdout_ids) != len(set(holdout_ids)):
        raise StrategyValidationError("duplicate_frozen_holdout_trade_id")
    oos_ids_all = [row.trade_id for segment in oos_rows for row in segment]
    if len(oos_ids_all) != len(set(oos_ids_all)) or set(holdout_ids) & set(oos_ids_all):
        raise StrategyValidationError("oos_or_holdout_trade_reused")
    if holdout_rows and oos_rows:
        last_oos = max(_utc(row.exit_time_utc, "exit_time_utc") for segment in oos_rows for row in segment)
        first_holdout = min(_utc(row.entry_time_utc, "entry_time_utc") for row in holdout_rows)
        if last_oos >= first_holdout:
            raise StrategyValidationError("frozen_holdout_not_after_walk_forward_oos")
    for row in holdout_rows:
        _validate_trade(row, strategy_id=strategy_id,
                        instrument_id=instrument_id, base_currency=policy.base_currency)
    if all_rows and max(_utc(row.exit_time_utc, "exit_time_utc") for row in all_rows) > as_of:
        raise StrategyValidationError("validation_as_of_precedes_dataset_data")
    if len(holdout_rows) < policy.minimum_holdout_trades:
        reasons.append("frozen_holdout_sample_below_policy")

    fold_metrics = tuple(_metrics(segment, policy.initial_equity) for segment in oos_rows)
    holdout_metrics = _metrics(holdout_rows, policy.initial_equity) if holdout_rows else None
    if not reasons:
        for index, metrics in enumerate(fold_metrics):
            if metrics["expectancy"] is None or metrics["expectancy"] < policy.minimum_expectancy:
                reasons.append(f"fold_{index + 1}:oos_expectancy_below_policy")
            pf = metrics["profit_factor"]
            if pf is None:
                if metrics["net_profit"] <= 0:
                    reasons.append(f"fold_{index + 1}:oos_profit_factor_undefined_without_profit")
            elif pf < policy.minimum_profit_factor:
                reasons.append(f"fold_{index + 1}:oos_profit_factor_below_policy")
            if metrics["max_drawdown_pct"] > policy.maximum_drawdown_pct:
                reasons.append(f"fold_{index + 1}:oos_drawdown_above_policy")
        if holdout_metrics is not None:
            if holdout_metrics["expectancy"] is None or holdout_metrics["expectancy"] < policy.minimum_expectancy:
                reasons.append("frozen_holdout_expectancy_below_policy")
            pf = holdout_metrics["profit_factor"]
            if pf is None:
                if holdout_metrics["net_profit"] <= 0:
                    reasons.append("frozen_holdout_profit_factor_undefined_without_profit")
            elif pf < policy.minimum_profit_factor:
                reasons.append("frozen_holdout_profit_factor_below_policy")
            if holdout_metrics["max_drawdown_pct"] > policy.maximum_drawdown_pct:
                reasons.append("frozen_holdout_drawdown_above_policy")

    if any("multiple_testing" in reason for reason in reasons):
        disposition = ValidationDisposition.INSUFFICIENT_DATA
    elif any(
        "sample_below_policy" in reason
        or "walk_forward_fold_count_below_policy" in reason
        or "segment_missing" in reason
        or "not_confirmed" in reason
        for reason in reasons
    ):
        disposition = ValidationDisposition.INSUFFICIENT_DATA
    elif reasons:
        disposition = ValidationDisposition.REJECT
    else:
        disposition = ValidationDisposition.PASS_FOR_HUMAN_REVIEW

    datasets = tuple(sorted({row.dataset_id for row in all_rows}))
    sources = tuple(sorted({source for row in all_rows for source in row.source_ids}))
    evidence = tuple(sorted({item for row in all_rows for item in row.evidence_ids}))
    manifest = _report_hash({
        "strategy_id": strategy_id, "strategy_version_hash": strategy_version_hash,
        "instrument_id": instrument_id, "as_of_utc": as_of_utc,
        "trades": sorted((row.trade_id, row.dataset_id, row.dataset_hash,
                          row.entry_time_utc, row.exit_time_utc, row.feature_as_of_utc,
                          row.net_pnl, row.source_ids, row.evidence_ids)
                         for row in all_rows),
    })
    payload = {
        "strategy_id": strategy_id, "strategy_version_hash": strategy_version_hash,
        "instrument_id": instrument_id, "as_of_utc": as_of_utc,
        "disposition": disposition.value, "reasons": sorted(set(reasons)),
        "fold_count": len(fold_metrics), "out_of_sample_metrics": fold_metrics,
        "frozen_holdout_metrics": holdout_metrics, "dataset_ids": datasets,
        "source_ids": sources, "evidence_ids": evidence,
        "dataset_manifest_hash": manifest,
    }
    digest = _report_hash(payload)
    return StrategyValidationReport(
        strategy_id, strategy_version_hash, instrument_id, as_of_utc,
        disposition, tuple(sorted(set(reasons))), len(fold_metrics),
        fold_metrics, holdout_metrics, datasets, sources, evidence, manifest, digest,
    )



def verify_strategy_validation_report(report: StrategyValidationReport) -> bool:
    """Check deterministic report integrity; this is not a digital signature."""
    if not isinstance(report, StrategyValidationReport):
        return False
    if not isinstance(report.disposition, ValidationDisposition):
        return False
    if report.human_approval_required is not True or report.execution_allowed is not False:
        return False
    if not isinstance(report.dataset_manifest_hash, str) or len(report.dataset_manifest_hash) != 64:
        return False
    try:
        int(report.dataset_manifest_hash, 16)
    except ValueError:
        return False
    payload = {
        "strategy_id": report.strategy_id,
        "strategy_version_hash": report.strategy_version_hash,
        "instrument_id": report.instrument_id,
        "as_of_utc": report.as_of_utc,
        "disposition": report.disposition.value,
        "reasons": list(report.reasons),
        "fold_count": report.fold_count,
        "out_of_sample_metrics": report.out_of_sample_metrics,
        "frozen_holdout_metrics": report.frozen_holdout_metrics,
        "dataset_ids": report.dataset_ids,
        "source_ids": report.source_ids,
        "evidence_ids": report.evidence_ids,
        "dataset_manifest_hash": report.dataset_manifest_hash,
    }
    try:
        return _report_hash(payload) == report.report_hash
    except (TypeError, ValueError):
        return False

def assert_no_execution_authority(report: StrategyValidationReport) -> None:
    if report.execution_allowed or not report.human_approval_required:
        raise StrategyValidationError("strategy_validation_must_not_grant_execution_authority")



# ---------------------------------------------------------------------------
# Feature ablation (G3 KEEP / PRUNE rule)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class FeatureAblationVerdict:
    feature_id: str
    verdict: str  # KEEP or PRUNE
    reasons: tuple[str, ...]
    baseline_oos_max_drawdown_pct: float | None
    feature_oos_max_drawdown_pct: float | None
    baseline_oos_expectancy: float | None
    feature_oos_expectancy: float | None
    human_approval_required: bool = True
    execution_allowed: bool = False


def _oos_summary(report: StrategyValidationReport) -> tuple[float | None, float | None]:
    """Worst OOS fold drawdown percent and trade-weighted OOS expectancy."""
    folds = list(report.out_of_sample_metrics or ())
    if report.frozen_holdout_metrics:
        folds.append(report.frozen_holdout_metrics)
    if not folds:
        return None, None
    drawdowns = [f.get("max_drawdown_pct") for f in folds]
    trades = sum(int(f.get("trade_count") or 0) for f in folds)
    net = sum(float(f.get("net_profit") or 0.0) for f in folds)
    if any(d is None for d in drawdowns) or trades <= 0:
        return None, None
    return max(float(d) for d in drawdowns), net / trades


def evaluate_feature_ablation(
    baseline: StrategyValidationReport,
    feature_on: StrategyValidationReport,
    *,
    feature_id: str,
    policy: ValidationPolicy,
    feature_policy: ValidationPolicy | None = None,
    max_drawdown_worsening_pct: float = 0.0,
    max_expectancy_worsening: float = 0.0,
) -> FeatureAblationVerdict:
    """Compare baseline vs feature-on validation on identical data/folds/policy.

    KEEP only when both reports are integrity-verified, comparable (same
    instrument, dataset ids, fold count and policy), the feature-on report
    is PASS_FOR_HUMAN_REVIEW, and out-of-sample drawdown / expectancy are not
    worse than baseline beyond the stated tolerances. Anything else is PRUNE
    (fail closed). The verdict never grants execution authority.
    """
    if not isinstance(feature_id, str) or not feature_id.strip():
        raise StrategyValidationError("feature_id_required")
    if not isinstance(policy, ValidationPolicy):
        raise StrategyValidationError("typed_validation_policy_required")
    policy.validate()
    tol_dd = _number("max_drawdown_worsening_pct", max_drawdown_worsening_pct, minimum=0)
    tol_exp = _number("max_expectancy_worsening", max_expectancy_worsening, minimum=0)
    reasons: list[str] = []
    if feature_policy is not None and feature_policy != policy:
        reasons.append("validation_policy_mismatch")
    for name, report in (("baseline", baseline), ("feature_on", feature_on)):
        if not verify_strategy_validation_report(report):
            reasons.append(name + "_report_integrity_failed")
    if reasons and any(r.endswith("integrity_failed") for r in reasons):
        return FeatureAblationVerdict(feature_id, "PRUNE", tuple(reasons), None, None, None, None)
    if baseline.instrument_id != feature_on.instrument_id:
        reasons.append("instrument_mismatch")
    # The manifest hash covers trade outcomes (which differ by design), so the
    # same-dataset check compares the declared dataset identifiers instead.
    if tuple(baseline.dataset_ids) != tuple(feature_on.dataset_ids):
        reasons.append("dataset_mismatch")
    if baseline.fold_count != feature_on.fold_count:
        reasons.append("fold_count_mismatch")
    if feature_on.fold_count < policy.minimum_folds:
        reasons.append("insufficient_folds")
    if feature_on.disposition != ValidationDisposition.PASS_FOR_HUMAN_REVIEW:
        reasons.append("feature_on_not_passing:" + feature_on.disposition.value)
    base_dd, base_exp = _oos_summary(baseline)
    feat_dd, feat_exp = _oos_summary(feature_on)
    if None in (base_dd, base_exp, feat_dd, feat_exp):
        reasons.append("oos_metrics_unavailable")
    else:
        if feat_dd - base_dd > tol_dd + 1e-12:
            reasons.append("oos_drawdown_worsened")
        if base_exp - feat_exp > tol_exp + 1e-12:
            reasons.append("oos_expectancy_worsened")
    return FeatureAblationVerdict(
        feature_id, "KEEP" if not reasons else "PRUNE", tuple(reasons),
        base_dd, feat_dd, base_exp, feat_exp,
    )

