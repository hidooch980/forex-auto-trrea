"""Deterministic Japanese candlestick pattern recognition.

Patterns are descriptive candidates, not probabilities or trade signals.
Only candles at or before the requested closed-bar cutoff are inspected.
"""
from __future__ import annotations

from typing import Iterable
from mgx.chart_geometry import GeometryCandle, GeometryError, validate_candles


def _metrics(c: GeometryCandle) -> dict[str, float | bool]:
    span = c.high - c.low
    body = abs(c.close - c.open)
    upper = c.high - max(c.open, c.close)
    lower = min(c.open, c.close) - c.low
    if span <= 0:
        raise GeometryError("zero_range_candle")
    return {
        "range": span, "body": body, "upper": upper, "lower": lower,
        "body_ratio": body / span, "upper_ratio": upper / span,
        "lower_ratio": lower / span, "bullish": c.close > c.open,
        "bearish": c.close < c.open,
    }


def _context(rows: tuple[GeometryCandle, ...], start: int) -> str:
    """Simple prior-only directional context; never reads the pattern candles."""
    if start < 5:
        return "UNKNOWN_INSUFFICIENT_PRIOR_BARS"
    prior = rows[start - 5:start]
    delta = prior[-1].close - prior[0].close
    scale = sum(x.high - x.low for x in prior) / len(prior)
    if scale <= 0:
        return "UNKNOWN_INVALID_RANGE"
    if delta >= 0.8 * scale:
        return "UPTREND"
    if delta <= -0.8 * scale:
        return "DOWNTREND"
    return "RANGE_OR_WEAK_TREND"


def _add(out: list[dict], name: str, direction: str, start: int, end: int,
         rows: tuple[GeometryCandle, ...], strength: float, note: str) -> None:
    out.append({
        "pattern": name, "direction": direction,
        "start_index": start, "end_index": end,
        "start_utc": rows[start].timestamp_utc,
        "end_utc": rows[end].timestamp_utc,
        "context": _context(rows, start),
        "shape_strength_score": round(max(0.0, min(100.0, strength)), 1),
        "score_semantics": "RULE_BASED_SHAPE_FIT_NOT_PROBABILITY",
        "note": note,
        "is_trade_signal": False,
    })


def detect_candlestick_patterns(
    candles: Iterable[GeometryCandle], *, as_of_index: int | None = None,
    doji_body_max: float = 0.10, long_body_min: float = 0.60,
    shadow_dominance: float = 2.0, tweezer_tolerance_fraction: float = 0.001,
) -> tuple[dict, ...]:
    """Detect common one-, two- and three-candle patterns up to a closed-bar cutoff."""
    # Validate scalar parameters before processing input.
    for name, value, low, high in (
        ("doji_body_max", doji_body_max, 0.01, 0.25),
        ("long_body_min", long_body_min, 0.30, 0.95),
        ("shadow_dominance", shadow_dominance, 1.0, 5.0),
        ("tweezer_tolerance_fraction", tweezer_tolerance_fraction, 0.00001, 0.05),
    ):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
            raise GeometryError(f"invalid_{name}")

    raw = tuple(candles)
    if isinstance(as_of_index, bool) or (as_of_index is not None and not isinstance(as_of_index, int)):
        raise GeometryError("invalid_as_of_index")
    cutoff = len(raw) - 1 if as_of_index is None else as_of_index
    if cutoff < 4 or cutoff >= len(raw):
        raise GeometryError("invalid_as_of_index")
    # Exclude every candle after the point-in-time cutoff before validation and analysis.
    rows = validate_candles(raw[:cutoff + 1])
    out: list[dict] = []

    for i, c in enumerate(rows):
        m = _metrics(c)
        b, u, l, r = (m["body"], m["upper"], m["lower"], m["range"])
        if m["body_ratio"] <= doji_body_max:
            _add(out, "DOJI", "NEUTRAL", i, i, rows, 100 * (1 - m["body_ratio"] / doji_body_max),
                 "Small real body relative to full range; context required.")
            if l / r >= 0.60 and u / r <= 0.10:
                _add(out, "DRAGONFLY_DOJI", "POTENTIALLY_BULLISH", i, i, rows, 90,
                     "Long lower shadow and very small upper shadow.")
            elif u / r >= 0.60 and l / r <= 0.10:
                _add(out, "GRAVESTONE_DOJI", "POTENTIALLY_BEARISH", i, i, rows, 90,
                     "Long upper shadow and very small lower shadow.")
        if b / r >= long_body_min:
            _add(out, "MARUBOZU", "BULLISH" if m["bullish"] else "BEARISH" if m["bearish"] else "NEUTRAL",
                 i, i, rows, min(100, 100 * b / r), "Large body with limited shadows.")
        if b / r <= 0.30 and u / r >= 0.20 and l / r >= 0.20:
            _add(out, "SPINNING_TOP", "NEUTRAL", i, i, rows, 85,
                 "Small body with shadows on both sides; indecision candidate.")
        if b / r <= 0.35 and l >= shadow_dominance * max(b, r * 0.02) and u / r <= 0.20:
            ctx = _context(rows, i)
            name = ("HAMMER" if ctx == "DOWNTREND" else "HANGING_MAN_CANDIDATE" if ctx == "UPTREND" else "LOWER_SHADOW_REVERSAL_CANDIDATE")
            _add(out, name, "POTENTIALLY_BULLISH" if name == "HAMMER" else "CONTEXT_REQUIRED",
                 i, i, rows, min(100, 60 + 20 * l / max(b, r * 0.02)),
                 "Long lower shadow; reversal interpretation requires prior downtrend and confirmation.")
        if b / r <= 0.35 and u >= shadow_dominance * max(b, r * 0.02) and l / r <= 0.20:
            ctx = _context(rows, i)
            name = ("SHOOTING_STAR" if ctx == "UPTREND" else "INVERTED_HAMMER_CANDIDATE" if ctx == "DOWNTREND" else "UPPER_SHADOW_REVERSAL_CANDIDATE")
            _add(out, name, "POTENTIALLY_BEARISH" if name == "SHOOTING_STAR" else "CONTEXT_REQUIRED",
                 i, i, rows, min(100, 60 + 20 * u / max(b, r * 0.02)),
                 "Long upper shadow; context and subsequent confirmation required.")

    for i in range(1, len(rows)):
        p, c = rows[i - 1], rows[i]
        pm, cm = _metrics(p), _metrics(c)
        p_lo, p_hi = sorted((p.open, p.close))
        c_lo, c_hi = sorted((c.open, c.close))
        prev_long = pm["body_ratio"] >= 0.45
        curr_long = cm["body_ratio"] >= 0.35
        if prev_long and curr_long and pm["bearish"] and cm["bullish"] and c_lo <= p_lo and c_hi >= p_hi:
            _add(out, "BULLISH_ENGULFING", "BULLISH", i-1, i, rows, 95,
                 "Current bullish real body engulfs prior bearish real body.")
        if prev_long and curr_long and pm["bullish"] and cm["bearish"] and c_lo <= p_lo and c_hi >= p_hi:
            _add(out, "BEARISH_ENGULFING", "BEARISH", i-1, i, rows, 95,
                 "Current bearish real body engulfs prior bullish real body.")
        if pm["body_ratio"] >= 0.45 and cm["body_ratio"] <= 0.35 and c_lo >= p_lo and c_hi <= p_hi:
            _add(out, "HARAMI", "NEUTRAL", i-1, i, rows, 80,
                 "Small real body contained within prior large real body.")
        if pm["bearish"] and cm["bullish"] and c.open < p.close and c.close > (p.open + p.close) / 2 and c.close < p.open:
            _add(out, "PIERCING_LINE", "POTENTIALLY_BULLISH", i-1, i, rows, 85,
                 "Bullish close penetrates above midpoint of prior bearish body.")
        if pm["bullish"] and cm["bearish"] and c.open > p.close and c.close < (p.open + p.close) / 2 and c.close > p.open:
            _add(out, "DARK_CLOUD_COVER", "POTENTIALLY_BEARISH", i-1, i, rows, 85,
                 "Bearish close penetrates below midpoint of prior bullish body.")
        tol = tweezer_tolerance_fraction * max(abs(p.high), abs(p.low), 1e-12)
        if abs(p.high - c.high) <= tol and pm["bullish"] and cm["bearish"]:
            _add(out, "TWEEZER_TOP", "POTENTIALLY_BEARISH", i-1, i, rows, 80,
                 "Two adjacent highs are within configured relative tolerance.")
        if abs(p.low - c.low) <= tol and pm["bearish"] and cm["bullish"]:
            _add(out, "TWEEZER_BOTTOM", "POTENTIALLY_BULLISH", i-1, i, rows, 80,
                 "Two adjacent lows are within configured relative tolerance.")

    for i in range(2, len(rows)):
        a, b, c = rows[i-2:i+1]
        am, bm, cm = _metrics(a), _metrics(b), _metrics(c)
        mid_a = (a.open + a.close) / 2
        if am["bearish"] and am["body_ratio"] >= long_body_min and bm["body_ratio"] <= 0.35 and cm["bullish"] and cm["body_ratio"] >= 0.45 and c.close > mid_a:
            _add(out, "MORNING_STAR", "POTENTIALLY_BULLISH", i-2, i, rows, 90,
                 "Bearish long body, small middle body, bullish close above first-body midpoint.")
        if am["bullish"] and am["body_ratio"] >= long_body_min and bm["body_ratio"] <= 0.35 and cm["bearish"] and cm["body_ratio"] >= 0.45 and c.close < mid_a:
            _add(out, "EVENING_STAR", "POTENTIALLY_BEARISH", i-2, i, rows, 90,
                 "Bullish long body, small middle body, bearish close below first-body midpoint.")
        if all(x["bullish"] and x["body_ratio"] >= 0.45 for x in (am, bm, cm)) and a.close < b.close < c.close:
            _add(out, "THREE_WHITE_SOLDIERS", "BULLISH", i-2, i, rows, 88,
                 "Three consecutive bullish candles with rising closes.")
        if all(x["bearish"] and x["body_ratio"] >= 0.45 for x in (am, bm, cm)) and a.close > b.close > c.close:
            _add(out, "THREE_BLACK_CROWS", "BEARISH", i-2, i, rows, 88,
                 "Three consecutive bearish candles with falling closes.")

    return tuple(sorted(out, key=lambda x: (x["end_index"], x["start_index"], x["pattern"])))
