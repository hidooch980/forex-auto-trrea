"""Offline market-structure research: Order Blocks and trendline candidates."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from mgx.chart_geometry import (
    GeometryCandle,
    GeometryError,
    confirmed_pivots as geometry_confirmed_pivots,
    validate_candles as validate_geometry_candles,
)


class MarketStructureError(ValueError):
    """Invalid OHLC input or analysis parameters."""


@dataclass(frozen=True)
class Candle:
    timestamp_utc: str
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0


@dataclass(frozen=True)
class Pivot:
    kind: str
    index: int
    confirmed_index: int
    price: float


def _geometry_rows(candles: Iterable[Candle]) -> tuple[GeometryCandle, ...]:
    try:
        rows = tuple(candles)
    except TypeError as exc:
        raise MarketStructureError("candles must be iterable") from exc
    converted = []
    for index, row in enumerate(rows):
        if not isinstance(row, Candle):
            raise MarketStructureError(f"candle {index}: expected Candle")
        converted.append(
            GeometryCandle(
                timestamp_utc=row.timestamp_utc,
                open=row.open,
                high=row.high,
                low=row.low,
                close=row.close,
                volume=row.volume,
                volume_kind="UNKNOWN",
            )
        )
    return tuple(converted)


def validate_candles(candles: Iterable[Candle]) -> tuple[Candle, ...]:
    try:
        rows = tuple(candles)
        geometry_rows = _geometry_rows(rows)
        validate_geometry_candles(geometry_rows)
    except GeometryError as exc:
        raise MarketStructureError(str(exc)) from exc
    return rows


def confirmed_pivots(
    candles: Iterable[Candle], *, left: int = 2, right: int = 2
) -> tuple[Pivot, ...]:
    geometry_rows = _geometry_rows(candles)
    try:
        points = geometry_confirmed_pivots(
            geometry_rows, left=left, right=right
        )
    except GeometryError as exc:
        raise MarketStructureError(str(exc)) from exc
    return tuple(
        Pivot(
            kind=point.kind.lower(),
            index=point.index,
            confirmed_index=point.confirmed_index,
            price=point.price,
        )
        for point in points
    )


def detect_order_blocks(candles: Iterable[Candle], *, pivot_left: int = 2,
                         pivot_right: int = 2, lookback: int = 12,
                         as_of_index: int | None = None) -> tuple[dict, ...]:
    """Detect OB candidates using data available no later than the selected cutoff.

    as_of_index is inclusive. Defaults to the latest candle. Historical
    backtests must pass the index available at each simulated decision time;
    future candles are excluded from both candidate discovery and lifecycle
    status calculation.
    """
    all_rows = validate_candles(candles)
    if isinstance(as_of_index, bool) or (
        as_of_index is not None and not isinstance(as_of_index, int)
    ):
        raise MarketStructureError("as_of_index must be an integer candle index")
    cutoff = len(all_rows) - 1 if as_of_index is None else as_of_index
    if cutoff < 4 or cutoff >= len(all_rows):
        raise MarketStructureError("as_of_index must select at least five available candles")
    rows = all_rows[:cutoff + 1]
    if isinstance(lookback, bool) or not isinstance(lookback, int) or lookback < 1:
        raise MarketStructureError("lookback must be a positive integer")
    pivots, candidates = confirmed_pivots(rows, left=pivot_left, right=pivot_right), []
    for i, candle in enumerate(rows):
        eligible = [p for p in pivots if p.confirmed_index < i]
        for kind, broken in (("bullish", "high"), ("bearish", "low")):
            prior = [p for p in eligible if p.kind == broken and
                     (p.price < candle.close if kind == "bullish" else p.price > candle.close)]
            if not prior:
                continue
            swing = (max(prior, key=lambda p: p.price) if kind == "bullish"
                     else min(prior, key=lambda p: p.price))
            previous_close = rows[i - 1].close if i > 0 else candle.open
            if kind == "bullish" and not (
                previous_close <= swing.price and candle.close > swing.price
                and candle.close > candle.open
            ):
                continue
            if kind == "bearish" and not (
                previous_close >= swing.price and candle.close < swing.price
                and candle.close < candle.open
            ):
                continue
            start = max(0, i - lookback)
            opposing = [j for j in range(start, i) if
                        (rows[j].close < rows[j].open if kind == "bullish"
                         else rows[j].close > rows[j].open)]
            if not opposing:
                continue
            origin = opposing[-1]
            zone_low, zone_high = rows[origin].low, rows[origin].high
            later = rows[i+1:]
            invalidated = (any(x.close < zone_low for x in later) if kind == "bullish"
                           else any(x.close > zone_high for x in later))
            mitigated = any(x.low <= zone_high and x.high >= zone_low for x in later)
            candidates.append({
                "kind": kind, "origin_index": origin, "displacement_index": i,
                "as_of_index": cutoff, "as_of_timestamp_utc": rows[-1].timestamp_utc,
                "swing_index": swing.index, "swing_confirmed_index": swing.confirmed_index,
                "zone_low": zone_low, "zone_high": zone_high,
                "status": "invalidated" if invalidated else ("mitigated" if mitigated else "unmitigated"),
                "evidence": "close_break_of_confirmed_swing_plus_opposing_candle",
                "is_trade_signal": False,
            })
    unique = {}
    for item in candidates:
        unique[(item["kind"], item["displacement_index"], item["origin_index"])] = item
    return tuple(unique.values())

def detect_trendlines(candles: Iterable[Candle], *, left: int = 2, right: int = 2,
                      tolerance_fraction: float = 0.001) -> tuple[dict, ...]:
    """Build support/resistance candidates from the latest two confirmed pivots."""
    rows = validate_candles(candles)
    if (isinstance(tolerance_fraction, bool)
            or not isinstance(tolerance_fraction, (int, float))
            or not float("-inf") < tolerance_fraction < float("inf")
            or not 0 <= tolerance_fraction <= 0.05):
        raise MarketStructureError("tolerance_fraction must be finite and between 0 and 0.05")
    pivots, output = confirmed_pivots(rows, left=left, right=right), []
    for kind in ("low", "high"):
        points = [p for p in pivots if p.kind == kind and p.confirmed_index < len(rows)]
        if len(points) < 2:
            continue
        first, second = points[-2], points[-1]
        if second.index <= first.index:
            continue
        slope = (second.price - first.price) / (second.index - first.index)
        touches = []
        for p in points:
            projected = first.price + slope * (p.index - first.index)
            scale = max(abs(p.price), abs(projected), 1e-12)
            if abs(p.price - projected) / scale <= tolerance_fraction:
                touches.append(p.index)
        output.append({
            "kind": "support" if kind == "low" else "resistance",
            "anchor_indices": (first.index, second.index),
            "anchor_confirmed_indices": (first.confirmed_index, second.confirmed_index),
            "slope_per_candle": slope, "touch_count": len(touches),
            "touch_indices": tuple(touches), "validated_by_third_touch": len(touches) >= 3,
            "tolerance_fraction": tolerance_fraction, "is_trade_signal": False,
        })
    return tuple(output)
