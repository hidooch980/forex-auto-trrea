"""Deterministic descriptive indicators over validated persisted OHLCV candles.

No indicator in this module is a trade signal or a probability estimate.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Iterable

from mgx.market_structure import Candle, Pivot, validate_candles


class TechnicalIndicatorError(ValueError):
    """Invalid indicator input."""


@dataclass(frozen=True)
class FibonacciLevel:
    ratio: float
    price: float
    swing_start_index: int
    swing_end_index: int
    direction: str


@dataclass(frozen=True)
class TechnicalIndicators:
    atr: float | None
    atr_period: int
    rsi: float | None
    rsi_period: int
    fibonacci_levels: tuple[FibonacciLevel, ...]
    cumulative_vwap: float | None
    volume_status: str
    indicator_status: str
    is_trade_signal: bool = False


def _positive_period(value: int, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 2 or value > 500:
        raise TechnicalIndicatorError(name + "_must_be_integer_2_to_500")
    return value


def _latest_confirmed_swing(pivots: Iterable[Pivot], candle_count: int):
    valid = [p for p in pivots if p.confirmed_index < candle_count]
    valid.sort(key=lambda p: (p.confirmed_index, p.index, p.kind))
    for end in reversed(valid):
        for start in reversed(valid):
            if start.index >= end.index or start.kind == end.kind:
                continue
            if start.kind == "low" and end.kind == "high":
                return start, end, "UP"
            if start.kind == "high" and end.kind == "low":
                return start, end, "DOWN"
    return None


def calculate_technical_indicators(
    candles: Iterable[Candle],
    pivots: Iterable[Pivot],
    *,
    atr_period: int = 14,
    rsi_period: int = 14,
) -> TechnicalIndicators:
    rows = validate_candles(candles)
    atr_period = _positive_period(atr_period, "atr_period")
    rsi_period = _positive_period(rsi_period, "rsi_period")
    pivot_rows = tuple(pivots)
    if any(not isinstance(p, Pivot) for p in pivot_rows):
        raise TechnicalIndicatorError("pivots_must_be_validated_pivot_objects")
    if any(p.index < 0 or p.confirmed_index >= len(rows) or p.index >= len(rows)
           or p.confirmed_index < p.index for p in pivot_rows):
        raise TechnicalIndicatorError("pivot_indices_out_of_range_or_unconfirmed")

    true_ranges = []
    for index, row in enumerate(rows):
        previous_close = rows[index - 1].close if index else row.close
        true_ranges.append(max(
            row.high - row.low,
            abs(row.high - previous_close),
            abs(row.low - previous_close),
        ))
    atr = None
    if len(true_ranges) >= atr_period:
        # Simple average true range; the smoothing method is explicit in the output docs.
        atr = sum(true_ranges[-atr_period:]) / atr_period

    changes = [rows[i].close - rows[i - 1].close for i in range(1, len(rows))]
    rsi = None
    if len(changes) >= rsi_period:
        window = changes[-rsi_period:]
        gains = sum(max(value, 0.0) for value in window) / rsi_period
        losses = sum(max(-value, 0.0) for value in window) / rsi_period
        if losses == 0:
            rsi = 100.0 if gains > 0 else 50.0
        else:
            rsi = 100.0 - (100.0 / (1.0 + gains / losses))

    swing = _latest_confirmed_swing(pivot_rows, len(rows))
    fib = ()
    if swing is not None:
        start, end, direction = swing
        low, high = sorted((float(start.price), float(end.price)))
        span = high - low
        if span > 0:
            ratios = (0.236, 0.382, 0.5, 0.618, 0.786)
            fib = tuple(FibonacciLevel(
                ratio=ratio,
                price=(high - span * ratio if direction == "UP" else low + span * ratio),
                swing_start_index=start.index, swing_end_index=end.index,
                direction=direction,
            ) for ratio in ratios)

    total_volume = sum(row.volume for row in rows)
    vwap = None
    volume_status = "VOLUME_UNAVAILABLE_OR_ZERO"
    if total_volume > 0:
        vwap = sum(((row.high + row.low + row.close) / 3.0) * row.volume
                   for row in rows) / total_volume
        volume_status = "CUMULATIVE_WINDOW_VWAP_NOT_SESSION_VWAP"
    values = [value for value in (atr, rsi, vwap) if value is not None]
    if any(not math.isfinite(value) for value in values):
        raise TechnicalIndicatorError("indicator_result_non_finite")
    core_history_available = atr is not None and rsi is not None
    status = ("AVAILABLE" if core_history_available else
              ("PARTIAL" if fib or vwap is not None else "INSUFFICIENT_HISTORY"))
    return TechnicalIndicators(
        atr=atr, atr_period=atr_period, rsi=rsi, rsi_period=rsi_period,
        fibonacci_levels=fib, cumulative_vwap=vwap, volume_status=volume_status,
        indicator_status=status,
    )
