"""Deterministic breakout, fake-breakout, retest and range research.

All outputs are descriptive candidates, never trade signals or order commands.
Only closed candles supplied by the caller are consumed; no future bars are read
beyond the inclusive as_of_index cutoff.
"""
from __future__ import annotations

from math import isfinite
from typing import Iterable

from mgx.market_structure import Candle, MarketStructureError, validate_candles


def _window(value: int, name: str, minimum: int = 2) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise MarketStructureError(f"{name} must be an integer >= {minimum}")


def _cutoff(rows: tuple[Candle, ...], as_of_index: int | None) -> tuple[Candle, ...]:
    if as_of_index is None:
        return rows
    if isinstance(as_of_index, bool) or not isinstance(as_of_index, int):
        raise MarketStructureError("as_of_index must be an integer")
    if as_of_index < 4 or as_of_index >= len(rows):
        raise MarketStructureError("as_of_index must select at least five available candles")
    return rows[:as_of_index + 1]


def detect_ranges(
    candles: Iterable[Candle], *, lookback: int = 20,
    max_width_fraction: float = 0.02, min_touches: int = 2,
    tolerance_fraction: float = 0.002, as_of_index: int | None = None,
) -> tuple[dict, ...]:
    """Find compact rolling ranges with repeated proximity to both boundaries."""
    all_rows = validate_candles(candles)
    rows = _cutoff(all_rows, as_of_index)
    _window(lookback, "lookback", 5)
    _window(min_touches, "min_touches", 1)
    for value, name, upper in (
        (max_width_fraction, "max_width_fraction", 0.20),
        (tolerance_fraction, "tolerance_fraction", 0.05),
    ):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value) or not 0 < value <= upper:
            raise MarketStructureError(f"{name} must be finite and in (0, {upper}]")
    output = []
    if len(rows) < lookback:
        return ()
    start = len(rows) - lookback
    window = rows[start:]
    ceiling = max(c.high for c in window)
    floor = min(c.low for c in window)
    midpoint = (ceiling + floor) / 2
    width = (ceiling - floor) / midpoint
    if width > max_width_fraction:
        return ()
    upper_touches = sum(c.high >= ceiling * (1 - tolerance_fraction) for c in window)
    lower_touches = sum(c.low <= floor * (1 + tolerance_fraction) for c in window)
    if upper_touches < min_touches or lower_touches < min_touches:
        return ()
    last = rows[-1]
    output.append({
        "kind": "range", "start_index": start, "end_index": len(rows) - 1,
        "ceiling": ceiling, "floor": floor, "width_fraction": width,
        "upper_touches": upper_touches, "lower_touches": lower_touches,
        "status": "inside" if floor <= last.close <= ceiling else "boundary_breached",
        "as_of_index": len(rows) - 1, "is_trade_signal": False,
    })
    return tuple(output)


def detect_breakouts(
    candles: Iterable[Candle], *, lookback: int = 20,
    as_of_index: int | None = None, fake_breakout_window: int = 3,
    retest_tolerance_fraction: float = 0.002,
) -> tuple[dict, ...]:
    """Detect close-confirmed range-boundary breaks and classify subsequent behavior.

    A breakout is first marked provisional. A later close back inside the prior
    range within fake_breakout_window classifies it as fake. A later touch of the
    broken boundary followed by a close in breakout direction is a retest.
    """
    all_rows = validate_candles(candles)
    rows = _cutoff(all_rows, as_of_index)
    _window(lookback, "lookback", 5)
    _window(fake_breakout_window, "fake_breakout_window", 1)
    if (isinstance(retest_tolerance_fraction, bool)
            or not isinstance(retest_tolerance_fraction, (int, float))
            or not isfinite(retest_tolerance_fraction)
            or not 0 < retest_tolerance_fraction <= 0.05):
        raise MarketStructureError("retest_tolerance_fraction must be finite and in (0, 0.05]")
    output = []
    for i in range(lookback, len(rows)):
        prior = rows[i - lookback:i]
        ceiling = max(c.high for c in prior)
        floor = min(c.low for c in prior)
        candle = rows[i]
        direction = "bullish" if candle.close > ceiling else (
            "bearish" if candle.close < floor else None
        )
        if direction is None:
            continue
        boundary = ceiling if direction == "bullish" else floor
        follow = rows[i + 1:min(len(rows), i + fake_breakout_window + 1)]
        fake = any(
            c.close <= ceiling if direction == "bullish" else c.close >= floor
            for c in follow
        )
        retest = False
        retest_index = None
        if not fake:
            for j, c in enumerate(follow, start=i + 1):
                touched = (
                    c.low <= boundary * (1 + retest_tolerance_fraction)
                    if direction == "bullish"
                    else c.high >= boundary * (1 - retest_tolerance_fraction)
                )
                held = c.close > boundary if direction == "bullish" else c.close < boundary
                if touched and held:
                    retest, retest_index = True, j
                    break
        status = "fake_breakout" if fake else (
            "breakout_retest_confirmed" if retest else "breakout_provisional"
        )
        output.append({
            "kind": "breakout", "direction": direction, "index": i,
            "boundary": boundary, "prior_range_high": ceiling,
            "prior_range_low": floor, "status": status,
            "retest_index": retest_index, "as_of_index": len(rows) - 1,
            "followup_bars_observed": len(follow),
            "is_trade_signal": False,
        })
    return tuple(output)


def detect_pullbacks(
    candles: Iterable[Candle], *, lookback: int = 20,
    as_of_index: int | None = None, tolerance_fraction: float = 0.003,
    max_wait_bars: int = 8,
) -> tuple[dict, ...]:
    """Identify retests after a close-confirmed breakout; not every retracement."""
    all_rows = validate_candles(candles)
    rows = _cutoff(all_rows, as_of_index)
    _window(lookback, "lookback", 5)
    _window(max_wait_bars, "max_wait_bars", 1)
    if (isinstance(tolerance_fraction, bool) or not isinstance(tolerance_fraction, (int, float))
            or not isfinite(tolerance_fraction) or not 0 < tolerance_fraction <= 0.05):
        raise MarketStructureError("tolerance_fraction must be finite and in (0, 0.05]")
    events = detect_breakouts(rows, lookback=lookback, as_of_index=len(rows) - 1)
    output = []
    for event in events:
        if event["status"] == "fake_breakout":
            continue
        i, boundary, direction = event["index"], event["boundary"], event["direction"]
        end = min(len(rows), i + max_wait_bars + 1)
        for j in range(i + 1, end):
            c = rows[j]
            touched = (
                c.low <= boundary * (1 + tolerance_fraction)
                if direction == "bullish"
                else c.high >= boundary * (1 - tolerance_fraction)
            )
            held = c.close > boundary if direction == "bullish" else c.close < boundary
            if touched and held:
                output.append({
                    "kind": "pullback_retest", "direction": direction,
                    "breakout_index": i, "retest_index": j, "boundary": boundary,
                    "status": "retest_held", "as_of_index": len(rows) - 1,
                    "is_trade_signal": False,
                })
                break
    return tuple(output)
