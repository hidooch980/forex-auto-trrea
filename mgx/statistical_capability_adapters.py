"""D02 quantitative/statistical research adapter for the canonical MGXCore.

Uses only frozen, operator-supplied out-of-sample return observations. The
adapter provides reproducible bootstrap uncertainty, an exact sign test with
Bonferroni family-wise correction, and offline Monte Carlo scenarios. It does
not infer calibrated probabilities, fetch data, select strategies, or trade.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import json
import math
import random
from statistics import mean, stdev

from mgx.monte_carlo_lab import run_monte_carlo
from mgx.orchestrator import CapabilityBinding, ResearchRequest
from mgx.think_tank import EvidencePacket, Stance


@dataclass(frozen=True)
class StatisticalObservation:
    observed_at_utc: str
    fold_id: str
    split: str
    net_return: float


@dataclass(frozen=True)
class StatisticalResearchContext:
    strategy_id: str
    feature_version_hash: str
    dataset_id: str
    dataset_hash: str
    observations: tuple[StatisticalObservation, ...]
    frozen_dataset: bool
    source_ids: tuple[str, ...]
    evidence_ids: tuple[str, ...]
    trial_family_id: str
    trials_tested: int
    seed: int = 1701
    bootstrap_resamples: int = 1000
    monte_carlo_simulations: int = 2000
    horizon_periods: int = 20
    drawdown_limit: float = 0.20


def _utc(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError("statistical_timestamp_invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise ValueError("statistical_timestamp_must_be_utc")
    return parsed.astimezone(timezone.utc)


def _percentile(values: list[float], probability: float) -> float:
    ordered = sorted(values)
    position = (len(ordered) - 1) * probability
    low, high = math.floor(position), math.ceil(position)
    if low == high:
        return ordered[low]
    weight = position - low
    return ordered[low] * (1.0 - weight) + ordered[high] * weight


def _sign_test_two_sided(positive: int, negative: int) -> float:
    """Exact two-sided binomial sign-test p-value, excluding zero returns."""
    n = positive + negative
    if n == 0:
        return 1.0
    tail = min(positive, negative)
    # Log-binomial terms avoid underflow at the first tail term for large n.
    log_two = math.log(2.0)
    total = math.fsum(
        math.exp(
            math.lgamma(n + 1) - math.lgamma(k + 1)
            - math.lgamma(n - k + 1) - n * log_two
        )
        for k in range(tail + 1)
    )
    return min(1.0, 2.0 * total)


def _run_statistical_research(request: ResearchRequest) -> EvidencePacket:
    context = request.statistical_context
    if not isinstance(context, StatisticalResearchContext):
        raise ValueError("statistical_research_context_missing_or_invalid")
    if context.frozen_dataset is not True:
        raise ValueError("statistical_dataset_not_frozen")
    for field in ("strategy_id", "feature_version_hash", "dataset_id", "dataset_hash", "trial_family_id"):
        value = getattr(context, field)
        if not isinstance(value, str) or not value.strip():
            raise ValueError("statistical_" + field + "_missing")
    if len(context.feature_version_hash) != 64 or len(context.dataset_hash) != 64:
        raise ValueError("statistical_hash_must_be_sha256")
    try:
        int(context.feature_version_hash, 16)
        int(context.dataset_hash, 16)
    except ValueError as exc:
        raise ValueError("statistical_hash_must_be_sha256") from exc
    if (not isinstance(context.observations, tuple) or len(context.observations) < 30
            or len(context.observations) > 5000
            or any(not isinstance(item, StatisticalObservation) for item in context.observations)):
        raise ValueError("statistical_oos_observation_count_invalid")
    if (not isinstance(context.source_ids, tuple) or not context.source_ids
            or any(not isinstance(item, str) or not item.strip() for item in context.source_ids)
            or len(context.source_ids) != len(set(context.source_ids))
            or not isinstance(context.evidence_ids, tuple) or not context.evidence_ids
            or any(not isinstance(item, str) or not item.strip() for item in context.evidence_ids)
            or len(context.evidence_ids) != len(set(context.evidence_ids))):
        raise ValueError("statistical_source_or_evidence_lineage_invalid")
    for name, value, minimum, maximum in (
        ("trials_tested", context.trials_tested, 1, 1000000),
        ("seed", context.seed, 0, 2**32 - 1),
        ("bootstrap_resamples", context.bootstrap_resamples, 200, 10000),
        ("monte_carlo_simulations", context.monte_carlo_simulations, 100, 100000),
        ("horizon_periods", context.horizon_periods, 1, 10000),
    ):
        if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
            raise ValueError("statistical_" + name + "_out_of_range")
    if (isinstance(context.drawdown_limit, bool)
            or not isinstance(context.drawdown_limit, (int, float))
            or not math.isfinite(context.drawdown_limit)
            or not 0.001 <= context.drawdown_limit <= 1.0):
        raise ValueError("statistical_drawdown_limit_invalid")

    as_of = _utc(request.as_of_utc)
    canonical_rows = []
    values = []
    folds = set()
    for item in context.observations:
        observed = _utc(item.observed_at_utc)
        if observed > as_of:
            raise ValueError("statistical_observation_from_future")
        if not isinstance(item.fold_id, str) or not item.fold_id.strip():
            raise ValueError("statistical_fold_id_missing")
        if item.split != "OOS":
            raise ValueError("statistical_non_oos_observation_rejected")
        if (isinstance(item.net_return, bool)
                or not isinstance(item.net_return, (int, float))
                or not math.isfinite(item.net_return)
                or not -0.999 <= item.net_return <= 10.0):
            raise ValueError("statistical_net_return_invalid")
        folds.add(item.fold_id)
        values.append(float(item.net_return))
        canonical_rows.append({
            "observed_at_utc": observed.isoformat().replace("+00:00", "Z"),
            "fold_id": item.fold_id,
            "split": item.split,
            "net_return": float(item.net_return),
        })
    if len(folds) < 2:
        raise ValueError("statistical_multiple_oos_folds_required")
    canonical_rows.sort(key=lambda row: (row["observed_at_utc"], row["fold_id"], row["net_return"]))
    canonical_dataset = json.dumps(canonical_rows, sort_keys=True, separators=(",", ":"), allow_nan=False)
    actual_dataset_hash = hashlib.sha256(canonical_dataset.encode()).hexdigest()
    if actual_dataset_hash != context.dataset_hash:
        raise ValueError("statistical_frozen_dataset_hash_mismatch")
    if not any(value != values[0] for value in values[1:]):
        raise ValueError("statistical_returns_have_no_variation")

    rng = random.Random(context.seed)
    bootstrap_means = [
        mean(values[rng.randrange(len(values))] for _ in range(len(values)))
        for _ in range(context.bootstrap_resamples)
    ]
    ci_low = _percentile(bootstrap_means, 0.025)
    ci_high = _percentile(bootstrap_means, 0.975)
    positive = sum(value > 0 for value in values)
    negative = sum(value < 0 for value in values)
    zeros = len(values) - positive - negative
    raw_p = _sign_test_two_sided(positive, negative)
    adjusted_p = min(1.0, raw_p * context.trials_tested)
    mc = run_monte_carlo(
        values,
        seed=context.seed,
        simulations=context.monte_carlo_simulations,
        horizon_periods=context.horizon_periods,
        confidence_level=0.95,
        drawdown_limit=context.drawdown_limit,
    )
    report = {
        "schema_version": "1.0",
        "strategy_id": context.strategy_id,
        "instrument_id": request.instrument_id,
        "feature_version_hash": context.feature_version_hash,
        "dataset_id": context.dataset_id,
        "dataset_hash": actual_dataset_hash,
        "fold_count": len(folds),
        "oos_observation_count": len(values),
        "mean_net_return": mean(values),
        "median_net_return": _percentile(values, 0.5),
        "sample_std_net_return": stdev(values),
        "bootstrap_resamples": context.bootstrap_resamples,
        "bootstrap_mean_ci_95": [ci_low, ci_high],
        "bootstrap_probability_mean_positive": sum(x > 0 for x in bootstrap_means) / len(bootstrap_means),
        "sign_test": {
            "positive": positive,
            "negative": negative,
            "zero": zeros,
            "p_value_two_sided": raw_p,
            "trials_tested": context.trials_tested,
            "bonferroni_adjusted_p_value": adjusted_p,
            "family_wise_alpha": 0.05,
            "reject_null_after_correction": adjusted_p < 0.05,
        },
        "monte_carlo": {
            "seed": mc.seed,
            "simulations": mc.simulations,
            "horizon_periods": mc.horizon_periods,
            "terminal_return_mean": mc.terminal_return_mean,
            "terminal_return_median": mc.terminal_return_median,
            "terminal_return_var_95": mc.terminal_return_var,
            "terminal_return_cvar_95": mc.terminal_return_cvar,
            "probability_of_loss": mc.probability_of_loss,
            "probability_of_drawdown_breach": mc.probability_of_drawdown_breach,
            "max_drawdown_median": mc.max_drawdown_median,
            "max_drawdown_p95": mc.max_drawdown_p95,
            "assumptions": mc.assumptions,
        },
        "run_config": {
            "seed": context.seed,
            "trial_family_id": context.trial_family_id,
            "bootstrap_resamples": context.bootstrap_resamples,
            "monte_carlo_simulations": context.monte_carlo_simulations,
            "horizon_periods": context.horizon_periods,
        },
    }
    report_json = json.dumps(report, sort_keys=True, separators=(",", ":"), allow_nan=False)
    run_id = hashlib.sha256(report_json.encode()).hexdigest()
    return EvidencePacket(
        packet_id=f"{request.request_id}:quantitative-statistics",
        department_id="D02",
        specialist_role_id="T05",
        stance=Stance.NO_VIEW,
        evidence_ids=tuple(sorted(set(context.evidence_ids + (
            "dataset:" + actual_dataset_hash,
            "statistical-report:" + run_id,
        )))),
        source_ids=context.source_ids,
        dataset_id=context.dataset_id,
        as_of_utc=request.as_of_utc,
        quality_status="PASS",
        limitations=(
            "operator_supplied_frozen_out_of_sample_returns_only",
            "sign_test_is_not_a_test_of_mean_or_a_forecast",
            "bonferroni_correction_uses_operator_declared_trial_count",
            "bootstrap_and_iid_monte_carlo_do_not_model_regime_change_or_serial_dependence",
            "bootstrap_interval_is_not_a_calibrated_probability",
            "human_review_required",
            "execution_authority_not_granted",
            "statistical_run_id:" + run_id,
            "statistical_report_json:" + report_json,
        ),
    )


def build_statistical_capabilities() -> tuple[CapabilityBinding, ...]:
    return (
        CapabilityBinding("quantitative_statistical_research", "D02", _run_statistical_research),
    )
