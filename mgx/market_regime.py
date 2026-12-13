"""Point-in-time descriptive market-regime classifier.

Uses only supplied closed OHLC candles. Labels are deterministic research states,
not forecasts or calibrated probabilities. Thresholds are explicit policy inputs.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Iterable

from mgx.market_structure import Candle, MarketStructureError, validate_candles


class MarketRegimeError(ValueError):
    """Invalid regime input or policy."""


@dataclass(frozen=True)
class RegimePolicy:
    lookback: int = 30
    trend_efficiency_min: float = 0.55
    trend_move_atr_min: float = 2.0
    high_volatility_multiple: float = 1.8
    stability_windows: int = 3

    def validate(self) -> None:
        if isinstance(self.lookback, bool) or not isinstance(self.lookback, int) or not 10 <= self.lookback <= 500:
            raise MarketRegimeError("lookback_out_of_range")
        for name, value, low, high in (
            ("trend_efficiency_min", self.trend_efficiency_min, 0.1, 1.0),
            ("trend_move_atr_min", self.trend_move_atr_min, 0.1, 20.0),
            ("high_volatility_multiple", self.high_volatility_multiple, 1.0, 10.0),
        ):
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)) or not low <= value <= high:
                raise MarketRegimeError(name + "_out_of_range")
        if isinstance(self.stability_windows, bool) or not isinstance(self.stability_windows, int) or not 1 <= self.stability_windows <= 10:
            raise MarketRegimeError("stability_windows_out_of_range")


@dataclass(frozen=True)
class MarketRegimeReport:
    status: str
    regime: str
    direction: str
    efficiency_ratio: float
    net_move_atr: float
    atr_fraction: float
    volatility_multiple: float
    stability: str
    windows_agreeing: int
    windows_observed: int
    as_of_timestamp_utc: str
    policy: RegimePolicy
    evidence: tuple[str, ...]
    warnings: tuple[str, ...]
    is_trade_signal: bool = False
    execution_allowed: bool = False


def _features(rows: tuple[Candle, ...], start: int, end: int) -> tuple[float, float, float, str]:
    window = rows[start:end]
    closes = [row.close for row in window]
    path = sum(abs(closes[i] - closes[i - 1]) for i in range(1, len(closes)))
    net = closes[-1] - closes[0]
    efficiency = abs(net) / path if path else 0.0
    true_ranges = []
    for index in range(start, end):
        previous = rows[index - 1].close if index > 0 else rows[index].close
        row = rows[index]
        true_ranges.append(max(row.high - row.low, abs(row.high - previous), abs(row.low - previous)))
    atr = sum(true_ranges) / len(true_ranges)
    direction = "UP" if net > 0 else ("DOWN" if net < 0 else "FLAT")
    return efficiency, abs(net) / atr if atr else 0.0, atr / closes[-1], direction


def classify_market_regime(
    candles: Iterable[Candle], *, policy: RegimePolicy | None = None,
    as_of_index: int | None = None,
) -> MarketRegimeReport:
    policy = policy or RegimePolicy()
    if not isinstance(policy, RegimePolicy):
        raise MarketRegimeError("typed_regime_policy_required")
    policy.validate()
    all_rows = validate_candles(candles)
    if as_of_index is None:
        cutoff = len(all_rows) - 1
    elif isinstance(as_of_index, bool) or not isinstance(as_of_index, int):
        raise MarketRegimeError("as_of_index_must_be_integer")
    else:
        cutoff = as_of_index
    if cutoff < policy.lookback - 1 or cutoff >= len(all_rows):
        raise MarketRegimeError("regime_history_or_cutoff_invalid")
    rows = all_rows[:cutoff + 1]
    start = len(rows) - policy.lookback
    efficiency, move_atr, atr_fraction, direction = _features(rows, start, len(rows))
    prior_atrs = []
    for end in range(max(policy.lookback, len(rows) - policy.lookback * 6), len(rows) - policy.lookback + 1):
        _, _, fraction, _ = _features(rows, end - policy.lookback, end)
        prior_atrs.append(fraction)
    baseline = sorted(prior_atrs)
    median_atr = baseline[len(baseline) // 2] if baseline else atr_fraction
    vol_multiple = atr_fraction / median_atr if median_atr > 0 else 1.0

    if vol_multiple >= policy.high_volatility_multiple:
        regime = "HIGH_VOLATILITY"
    elif efficiency >= policy.trend_efficiency_min and move_atr >= policy.trend_move_atr_min:
        regime = "TRENDING_UP" if direction == "UP" else (
            "TRENDING_DOWN" if direction == "DOWN" else "TRANSITION"
        )
    elif efficiency <= 1.0 - policy.trend_efficiency_min:
        regime = "RANGE"
    else:
        regime = "TRANSITION"

    recent_labels = []
    windows = min(policy.stability_windows, len(rows) // policy.lookback)
    for offset in range(windows):
        end = len(rows) - offset * policy.lookback
        begin = end - policy.lookback
        e, m, v, d = _features(rows, begin, end)
        if v / median_atr >= policy.high_volatility_multiple:
            label = "HIGH_VOLATILITY"
        elif e >= policy.trend_efficiency_min and m >= policy.trend_move_atr_min:
            label = "TRENDING_UP" if d == "UP" else ("TRENDING_DOWN" if d == "DOWN" else "TRANSITION")
        elif e <= 1.0 - policy.trend_efficiency_min:
            label = "RANGE"
        else:
            label = "TRANSITION"
        recent_labels.append(label)
    agreeing = sum(label == regime for label in recent_labels)
    stability = "STABLE" if len(recent_labels) >= 2 and agreeing == len(recent_labels) else (
        "MIXED" if len(recent_labels) >= 2 else "INSUFFICIENT_WINDOWS"
    )
    return MarketRegimeReport(
        status="CLASSIFIED",
        regime=regime,
        direction=direction,
        efficiency_ratio=efficiency,
        net_move_atr=move_atr,
        atr_fraction=atr_fraction,
        volatility_multiple=vol_multiple,
        stability=stability,
        windows_agreeing=agreeing,
        windows_observed=len(recent_labels),
        as_of_timestamp_utc=rows[-1].timestamp_utc,
        policy=policy,
        evidence=("closed_ohlc_only", "close_path_efficiency", "true_range_volatility", "rolling_window_stability"),
        warnings=(
            "Regime thresholds are explicit heuristic policy values, not statistically calibrated probabilities.",
            "Historical regime labels may change when a later as-of cutoff is selected; each report is point-in-time.",
            "No cross-asset context is included in this single-instrument classifier.",
        ),
    )



# ---------------------------------------------------------------------------
# Unified regime + news + data-quality + multi-timeframe gate (research only).
# ---------------------------------------------------------------------------

REGIME_TO_SMART_EXIT_REGIME: dict[str, str] = {
    "TRENDING_UP": "TREND",
    "TRENDING_DOWN": "TREND",
    "RANGE": "RANGE",
    "TRANSITION": "RANGE",
    "HIGH_VOLATILITY": "HIGH_VOLATILITY",
}
REGIME_GATE_VERDICTS = ("ALLOW", "REDUCE", "BLOCK")


def to_smart_exit_regime(regime: str) -> str:
    """Map a classify_market_regime label onto mgx.smart_exit regime keys.

    Unknown labels fail closed with MarketRegimeError instead of silently
    falling back to smart_tpsl's default take-profit multiple.
    """
    try:
        return REGIME_TO_SMART_EXIT_REGIME[regime]
    except (KeyError, TypeError) as exc:
        raise MarketRegimeError("unknown_regime_label") from exc


@dataclass(frozen=True)
class RegimeGateDecision:
    verdict: str
    risk_multiplier: float
    regime: str
    smart_exit_regime: str
    reasons: tuple[str, ...]
    trade_signal: str = "NO_TRADE"
    execution_allowed: bool = False


def evaluate_regime_gate(
    regime_report: MarketRegimeReport,
    *,
    economic_event_gate: object | None,
    data_quality: object | None,
    multi_timeframe: object | None = None,
    instrument_id: str | None = None,
    reduce_multiplier: float = 0.5,
) -> RegimeGateDecision:
    """Combine regime, economic-event, data-quality and MTF evidence.

    The economic-event gate and data-quality report are mandatory: missing or
    non-clear evidence is BLOCK (no opt-out). HIGH_VOLATILITY / TRANSITION
    regimes, unstable regime windows and missing/incomplete multi-timeframe
    confluence reduce risk. The output is a research verdict only and never
    grants execution authority.
    """
    from mgx.economic_event_gate import EconomicEventGateReport, is_economic_event_gate_clear
    from mgx.market_data_quality.quality import QualityReport
    from mgx.multi_timeframe_confluence import MultiTimeframeBrief

    if (isinstance(reduce_multiplier, bool) or not isinstance(reduce_multiplier, (int, float))
            or not math.isfinite(float(reduce_multiplier)) or not 0 < reduce_multiplier < 1):
        raise MarketRegimeError("reduce_multiplier_out_of_range")
    block: list[str] = []
    reduce: list[str] = []
    regime = "UNKNOWN"
    exit_regime = "UNKNOWN"
    if not isinstance(regime_report, MarketRegimeReport) or regime_report.status != "CLASSIFIED":
        block.append("regime_unclassified")
    else:
        regime = regime_report.regime
        if regime not in REGIME_TO_SMART_EXIT_REGIME:
            block.append("regime_label_unknown")
        else:
            exit_regime = REGIME_TO_SMART_EXIT_REGIME[regime]
            if regime == "HIGH_VOLATILITY":
                reduce.append("regime_high_volatility")
            elif regime == "TRANSITION":
                reduce.append("regime_transition")
            if regime_report.stability != "STABLE":
                reduce.append("regime_stability_" + regime_report.stability.lower())
        if regime_report.execution_allowed or regime_report.is_trade_signal:
            block.append("regime_report_claims_authority")

    if not isinstance(economic_event_gate, EconomicEventGateReport):
        block.append("economic_event_gate_missing")
    else:
        if instrument_id is not None and economic_event_gate.instrument_id != instrument_id:
            block.append("economic_event_gate_instrument_mismatch")
        if not is_economic_event_gate_clear(economic_event_gate):
            block.append("economic_event_gate_not_clear:" + str(economic_event_gate.disposition))

    if not isinstance(data_quality, QualityReport):
        block.append("data_quality_missing")
    elif not data_quality.valid or data_quality.stale:
        block.append("data_quality_invalid")

    if multi_timeframe is None:
        reduce.append("multi_timeframe_missing")
    elif not isinstance(multi_timeframe, MultiTimeframeBrief) or multi_timeframe.execution_allowed:
        block.append("multi_timeframe_invalid")
    elif multi_timeframe.analyzed_timeframe_count < multi_timeframe.requested_timeframe_count:
        reduce.append("multi_timeframe_incomplete")
    elif instrument_id is not None and multi_timeframe.symbol != instrument_id:
        block.append("multi_timeframe_symbol_mismatch")

    if block:
        verdict, multiplier = "BLOCK", 0.0
    elif reduce:
        verdict, multiplier = "REDUCE", float(reduce_multiplier)
    else:
        verdict, multiplier = "ALLOW", 1.0
    return RegimeGateDecision(verdict, multiplier, regime, exit_regime, tuple(block + reduce))

