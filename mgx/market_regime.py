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
