"""Offline market-structure research: Order Blocks and trendline candidates."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable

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

def validate_candles(candles: Iterable[Candle]) -> tuple[Candle, ...]:
    rows = tuple(candles)
    if len(rows) < 5:
        raise MarketStructureError("at least five candles are required")
    previous = None
    for i, row in enumerate(rows):
        try:
            dt = datetime.fromisoformat(row.timestamp_utc.replace("Z", "+00:00"))
        except (AttributeError, ValueError) as exc:
            raise MarketStructureError(f"candle {i}: invalid timestamp_utc") from exc
        if dt.tzinfo is None or dt.utcoffset() != timezone.utc.utcoffset(dt):
            raise MarketStructureError(f"candle {i}: timestamp must be UTC")
        values = (row.open, row.high, row.low, row.close, row.volume)
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in values):
            raise MarketStructureError(f"candle {i}: OHLCV values must be numeric")
        if any(v != v or abs(v) == float("inf") for v in values):
            raise MarketStructureError(f"candle {i}: OHLCV values must be finite")
        if min(row.open, row.high, row.low, row.close) <= 0 or row.volume < 0:
            raise MarketStructureError(f"candle {i}: prices must be positive and volume nonnegative")
        if row.high < max(row.open, row.close, row.low) or row.low > min(row.open, row.close, row.high):
            raise MarketStructureError(f"candle {i}: inconsistent OHLC range")
        current = dt.astimezone(timezone.utc)
        if previous is not None and current <= previous:
            raise MarketStructureError("timestamps must be strictly increasing")
        previous = current
    return rows

def confirmed_pivots(candles: Iterable[Candle], *, left: int = 2, right: int = 2) -> tuple[Pivot, ...]:
    rows = validate_candles(candles)
    if (isinstance(left, bool) or not isinstance(left, int) or left < 1
            or isinstance(right, bool) or not isinstance(right, int) or right < 1):
        raise MarketStructureError("pivot left/right windows must be positive integers")
    found = []
    for i in range(left, len(rows) - right):
        window = rows[i-left:i+right+1]
        highs, lows = [c.high for c in window], [c.low for c in window]
        if rows[i].high == max(highs) and highs.count(rows[i].high) == 1:
            found.append(Pivot("high", i, i + right, rows[i].high))
        if rows[i].low == min(lows) and lows.count(rows[i].low) == 1:
            found.append(Pivot("low", i, i + right, rows[i].low))
    return tuple(sorted(found, key=lambda p: (p.confirmed_index, p.index, p.kind)))

def detect_structure_breaks(candles: Iterable[Candle], *, left: int = 2,
                             right: int = 2,
                             as_of_index: int | None = None) -> tuple[dict, ...]:
    """Detect close-confirmed BOS/CHoCH events from already-confirmed swing pivots.

    The first directional break bootstraps structure as BOS. A later break in
    the opposite direction is CHoCH; a same-direction break is BOS. Only bars
    through the inclusive as_of_index participate. This is descriptive evidence,
    not an entry signal or execution permission.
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
    pivots = confirmed_pivots(rows, left=left, right=right)
    broken: set[tuple[str, int]] = set()
    prior_direction = None
    events = []
    for index in range(1, len(rows)):
        eligible = [p for p in pivots if p.confirmed_index < index]
        candidates = []
        for kind, direction in (("high", "BULLISH"), ("low", "BEARISH")):
            levels = [p for p in eligible if p.kind == kind]
            if not levels:
                continue
            pivot = max(levels, key=lambda p: p.confirmed_index)
            key = (kind, pivot.index)
            if key in broken:
                continue
            crossed = (
                rows[index - 1].close <= pivot.price < rows[index].close
                if direction == "BULLISH" else
                rows[index - 1].close >= pivot.price > rows[index].close
            )
            if crossed:
                candidates.append((pivot, direction, key))
        # A single candle crossing both levels is ambiguous; retain neither.
        if len(candidates) != 1:
            continue
        pivot, direction, key = candidates[0]
        event_type = "CHoCH" if prior_direction and direction != prior_direction else "BOS"
        events.append({
            "event_type": event_type,
            "direction": direction,
            "break_index": index,
            "break_timestamp_utc": rows[index].timestamp_utc,
            "pivot_index": pivot.index,
            "pivot_confirmed_index": pivot.confirmed_index,
            "broken_level": pivot.price,
            "prior_structure_direction": prior_direction or "UNKNOWN",
            "as_of_index": cutoff,
            "is_trade_signal": False,
        })
        broken.add(key)
        prior_direction = direction
    return tuple(events)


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


def detect_fair_value_gaps(candles: Iterable[Candle], *,
                           min_gap_fraction: float = 0.0,
                           as_of_index: int | None = None) -> tuple[dict, ...]:
    """Detect three-candle FVGs and their post-formation lifecycle.

    Bullish: candle[3].low > candle[1].high. Bearish:
    candle[3].high < candle[1].low. The middle candle is retained as
    displacement context, not used as a trade trigger. Lifecycle uses only
    candles after formation through the inclusive as_of_index cutoff.
    """
    all_rows = validate_candles(candles)
    if (isinstance(as_of_index, bool) or
            (as_of_index is not None and not isinstance(as_of_index, int))):
        raise MarketStructureError("as_of_index must be an integer candle index")
    cutoff = len(all_rows) - 1 if as_of_index is None else as_of_index
    if cutoff < 4 or cutoff >= len(all_rows):
        raise MarketStructureError("as_of_index must select at least five available candles")
    if (isinstance(min_gap_fraction, bool)
            or not isinstance(min_gap_fraction, (int, float))
            or not float("-inf") < min_gap_fraction < float("inf")
            or not 0 <= min_gap_fraction <= 0.05):
        raise MarketStructureError("min_gap_fraction must be finite and between 0 and 0.05")
    rows = all_rows[:cutoff + 1]
    output = []
    for index in range(2, len(rows)):
        first, middle, third = rows[index - 2], rows[index - 1], rows[index]
        if third.low > first.high:
            kind, lower, upper = "bullish", first.high, third.low
        elif third.high < first.low:
            kind, lower, upper = "bearish", third.high, first.low
        else:
            continue
        gap_fraction = (upper - lower) / max((upper + lower) / 2.0, 1e-12)
        if gap_fraction < min_gap_fraction:
            continue
        later = rows[index + 1:]
        if kind == "bullish":
            invalidated = any(bar.close <= lower for bar in later)
        else:
            invalidated = any(bar.close >= upper for bar in later)
        mitigated = any(bar.low <= upper and bar.high >= lower for bar in later)
        output.append({
            "kind": kind,
            "formation_index": index,
            "formation_timestamp_utc": third.timestamp_utc,
            "first_candle_index": index - 2,
            "middle_candle_index": index - 1,
            "gap_low": lower,
            "gap_high": upper,
            "gap_fraction": gap_fraction,
            "middle_body_fraction": abs(middle.close - middle.open) / max(middle.high - middle.low, 1e-12),
            "as_of_index": cutoff,
            "as_of_timestamp_utc": rows[-1].timestamp_utc,
            "status": "invalidated" if invalidated else ("mitigated" if mitigated else "unmitigated"),
            "is_trade_signal": False,
        })
    return tuple(output)
