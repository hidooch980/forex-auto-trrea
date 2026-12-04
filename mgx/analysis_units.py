"""Independent, offline analytical units for MGX market research.

All outputs are descriptive features, never trade instructions. Inputs are
caller-supplied OHLCV candles; volume may be tick volume for OTC FX.
"""
from __future__ import annotations
from dataclasses import dataclass
from statistics import median
from typing import Iterable
from mgx.market_structure import Candle, MarketStructureError, confirmed_pivots, validate_candles

@dataclass(frozen=True)
class UnitResult:
    unit: str
    status: str
    metrics: dict
    evidence: tuple[str, ...]
    warnings: tuple[str, ...] = ()

def _positive_int(name: str, value: int, minimum: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise MarketStructureError(f"{name} must be an integer >= {minimum}")

def _rows(candles: Iterable[Candle], minimum: int = 5) -> tuple[Candle, ...]:
    rows = validate_candles(candles)
    if len(rows) < minimum:
        raise MarketStructureError(f"at least {minimum} candles are required")
    return rows

def volatility_unit(candles: Iterable[Candle], period: int = 14) -> UnitResult:
    _positive_int("period", period, 2)
    rows = _rows(candles, period + 1)
    tr = []
    for i in range(1, len(rows)):
        c, prev = rows[i], rows[i-1].close
        tr.append(max(c.high-c.low, abs(c.high-prev), abs(c.low-prev)))
    atr = sum(tr[-period:]) / period
    close = rows[-1].close
    return UnitResult("volatility", "measured", {
        "atr": atr, "atr_fraction": atr/close,
        "period": period, "last_close": close,
    }, ("true_range_from_ohlc",), ("ATR is descriptive; no universal high/low volatility threshold is assumed.",))

def regime_unit(candles: Iterable[Candle], period: int = 20) -> UnitResult:
    _positive_int("period", period, 2)
    rows = _rows(candles, period + 1)
    closes = [c.close for c in rows[-(period+1):]]
    path = sum(abs(closes[i]-closes[i-1]) for i in range(1,len(closes)))
    net = closes[-1]-closes[0]
    efficiency = abs(net)/path if path else 0.0
    direction = "up" if net > 0 else ("down" if net < 0 else "flat")
    return UnitResult("market_regime", "measured", {
        "direction_over_window": direction, "efficiency_ratio": efficiency,
        "net_change_fraction": net/closes[0], "period": period,
    }, ("close_path_efficiency_ratio",), ("Regime is a descriptive window classification, not a forecast.",))

def volume_unit(candles: Iterable[Candle], baseline: int = 20) -> UnitResult:
    _positive_int("baseline", baseline, 3)
    rows = _rows(candles, baseline + 1)
    reference = [c.volume for c in rows[-(baseline+1):-1]]
    base = median(reference)
    current = rows[-1].volume
    ratio = current/base if base > 0 else None
    warnings = []
    if base == 0:
        warnings.append("Prior median volume is zero; relative volume is undefined.")
    warnings.append("OTC FX volume is often tick volume, not consolidated traded volume.")
    return UnitResult("volume_participation", "measured" if ratio is not None else "insufficient_baseline", {
        "current_volume": current, "prior_median_volume": base,
        "relative_volume": ratio, "baseline_bars": baseline,
    }, ("current_volume_vs_prior_median",), tuple(warnings))

def liquidity_sweep_unit(candles: Iterable[Candle], lookback: int = 20) -> UnitResult:
    _positive_int("lookback", lookback, 3)
    rows = _rows(candles, lookback + 1)
    prior = rows[-(lookback+1):-1]
    last = rows[-1]
    prior_high, prior_low = max(c.high for c in prior), min(c.low for c in prior)
    swept_high = last.high > prior_high and last.close < prior_high
    swept_low = last.low < prior_low and last.close > prior_low
    events = []
    if swept_high: events.append("buy_side_sweep_candidate")
    if swept_low: events.append("sell_side_sweep_candidate")
    return UnitResult("liquidity_sweep", "candidate" if events else "not_observed", {
        "prior_high": prior_high, "prior_low": prior_low,
        "swept_high": swept_high, "swept_low": swept_low,
        "lookback": lookback,
    }, tuple(events) if events else ("no_sweep_in_latest_bar",),
       ("A wick-and-close pattern does not prove resting liquidity or stop execution.",))

def structure_unit(candles: Iterable[Candle], left: int = 2, right: int = 2) -> UnitResult:
    rows = _rows(candles)
    pivots = confirmed_pivots(rows, left=left, right=right)
    highs = [p for p in pivots if p.kind == "high" and p.confirmed_index < len(rows)]
    lows = [p for p in pivots if p.kind == "low" and p.confirmed_index < len(rows)]
    if not highs or not lows:
        return UnitResult("market_structure", "insufficient_structure", {
            "confirmed_highs": len(highs), "confirmed_lows": len(lows),
        }, (), ("Need confirmed swing highs and lows before classifying BOS/CHOCH.",))
    last = rows[-1]
    last_high, last_low = highs[-1], lows[-1]
    bos_up = last.close > last_high.price
    bos_down = last.close < last_low.price
    events = []
    if bos_up: events.append("close_above_last_confirmed_swing_high")
    if bos_down: events.append("close_below_last_confirmed_swing_low")
    # CHOCH needs a known prior directional structure; deliberately not inferred from one break.
    return UnitResult("market_structure", "break_candidate" if events else "no_new_break", {
        "last_confirmed_high": last_high.price, "last_high_confirmed_index": last_high.confirmed_index,
        "last_confirmed_low": last_low.price, "last_low_confirmed_index": last_low.confirmed_index,
        "break_up": bos_up, "break_down": bos_down,
    }, tuple(events), ("BOS/CHOCH labels require prior trend context; this unit reports only confirmed-level breaks.",))

def multi_timeframe_unit(timeframes: dict[str, Iterable[Candle]], period: int = 20) -> UnitResult:
    if not isinstance(timeframes, dict) or len(timeframes) < 2:
        raise MarketStructureError("at least two separately sourced timeframes are required")
    _positive_int("period", period, 2)
    if any(not isinstance(name, str) or not name.strip() for name in timeframes):
        raise MarketStructureError("timeframe names must be non-empty strings")
    results = {}
    directions = []
    for name, candles in sorted(timeframes.items()):
        r = regime_unit(candles, period=period)
        results[name] = r.metrics
        directions.append(r.metrics["direction_over_window"])
    nonflat = [d for d in directions if d != "flat"]
    aligned = bool(nonflat) and len(set(nonflat)) == 1 and len(nonflat) == len(directions)
    mixed = len(set(nonflat)) > 1
    status = "aligned" if aligned else ("conflicted" if mixed else "mixed_or_flat")
    return UnitResult("multi_timeframe", status, {
        "timeframes": results, "directions": directions,
        "all_nonflat_directions_aligned": aligned,
    }, tuple(f"{name}:{results[name]['direction_over_window']}" for name in sorted(results)),
       ("Timeframes must be independently timestamped/resampled from a documented source; do not assume candle alignment.",))

def run_analysis_suite(candles: Iterable[Candle], *, period: int = 14,
                       volume_baseline: int = 20, liquidity_lookback: int = 20) -> tuple[UnitResult, ...]:
    _positive_int("period", period, 2)
    _positive_int("volume_baseline", volume_baseline, 3)
    _positive_int("liquidity_lookback", liquidity_lookback, 3)
    rows = _rows(candles, max(period, volume_baseline, liquidity_lookback) + 1)
    return (
        volatility_unit(rows, period),
        regime_unit(rows, period),
        volume_unit(rows, volume_baseline),
        liquidity_sweep_unit(rows, liquidity_lookback),
        structure_unit(rows),
    )
