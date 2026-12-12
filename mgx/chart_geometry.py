"""MGX Advanced Chart Geometry Engine.

Deterministic, point-in-time geometry research primitives. No market-data
provider, chart renderer, AI agent, risk override, or order execution lives here.
All detections are descriptive candidates and never trade instructions.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
import hashlib
import json
import math
from typing import Iterable, Mapping, Sequence


class GeometryError(ValueError):
    """Invalid market data or geometry parameters."""


class LineStatus(str, Enum):
    ACTIVE = "ACTIVE"
    BROKEN = "BROKEN"
    INVALID = "INVALID"
    EXPIRED = "EXPIRED"


class LineSource(str, Enum):
    AUTOMATIC = "AUTOMATIC"
    MANUAL = "MANUAL"


class BreakoutState(str, Enum):
    NONE = "NONE"
    WICK_BREAK = "WICK_BREAK"
    CANDLE_CLOSE_BREAK = "CANDLE_CLOSE_BREAK"
    STRONG_MOMENTUM_BREAK = "STRONG_MOMENTUM_BREAK"
    VOLUME_CONFIRMED_BREAK = "VOLUME_CONFIRMED_BREAK"
    RETEST_PENDING = "RETEST_PENDING"
    RETEST_CONFIRMED = "RETEST_CONFIRMED"
    RETEST_EXPIRED = "RETEST_EXPIRED"
    FAILED_BREAKOUT = "FAILED_BREAKOUT"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"


@dataclass(frozen=True)
class GeometryCandle:
    timestamp_utc: str
    open: float
    high: float
    low: float
    close: float
    volume: float | None = None
    volume_kind: str = "UNKNOWN"


@dataclass(frozen=True)
class PivotPoint:
    kind: str
    index: int
    confirmed_index: int
    timestamp_utc: str
    price: float


@dataclass(frozen=True)
class ScoreEvidence:
    valid_touches: int | None = None
    freshness: float | None = None
    reaction_strength: float | None = None
    mtf_confirmation: float | None = None
    liquidity_confluence: float | None = None
    volume_confirmation: float | None = None
    structure_confirmation: float | None = None
    historical_validity: float | None = None
    penalties: float = 0.0


@dataclass(frozen=True)
class GeometryLine:
    line_id: str
    line_type: str
    symbol: str
    timeframe: str
    start_timestamp_utc: str
    end_timestamp_utc: str | None
    anchor_points: tuple[tuple[int, float], ...]
    slope_per_bar: float
    intercept_price: float
    created_at_utc: str
    updated_at_utc: str
    source: LineSource = LineSource.AUTOMATIC
    status: LineStatus = LineStatus.ACTIVE
    confidence_score: float | None = None
    confidence_state: str = "INSUFFICIENT_DATA"
    validation_history: tuple[str, ...] = ()
    metadata: Mapping[str, str] = field(default_factory=dict)

    def price_at(self, bar_index: int) -> float:
        if isinstance(bar_index, bool) or not isinstance(bar_index, int) or bar_index < 0:
            raise GeometryError("bar_index_must_be_nonnegative_integer")
        return self.intercept_price + self.slope_per_bar * bar_index


@dataclass(frozen=True)
class GeometryReport:
    symbol: str
    timeframe: str
    as_of_utc: str
    data_quality: str
    pivots: tuple[PivotPoint, ...]
    lines: tuple[GeometryLine, ...]
    notes: tuple[str, ...]
    is_trade_signal: bool = False
    fibonacci: tuple[dict, ...] = ()


def _utc(value: str) -> datetime:
    if not isinstance(value, str):
        raise GeometryError("timestamp_must_be_string")
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise GeometryError("invalid_timestamp") from exc
    if dt.tzinfo is None or dt.utcoffset() != timezone.utc.utcoffset(dt):
        raise GeometryError("timestamp_must_be_utc")
    return dt.astimezone(timezone.utc)


def _validate_fraction(value: float, *, field_name: str) -> float:
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value) or not 0 <= value <= 0.05):
        raise GeometryError(f"invalid_{field_name}")
    return float(value)


def _validate_instrument_identity(symbol: str, timeframe: str) -> None:
    if (not isinstance(symbol, str) or not symbol.strip()
            or not isinstance(timeframe, str) or not timeframe.strip()):
        raise GeometryError("symbol_and_timeframe_required")


def validate_candles(candles: Iterable[GeometryCandle]) -> tuple[GeometryCandle, ...]:
    try:
        rows = tuple(candles)
    except TypeError as exc:
        raise GeometryError("candles_must_be_iterable") from exc
    if len(rows) < 5:
        raise GeometryError("at_least_five_candles_required")
    previous = None
    for i, c in enumerate(rows):
        if not isinstance(c, GeometryCandle):
            raise GeometryError(f"candle_{i}_must_be_geometry_candle")
        dt = _utc(c.timestamp_utc)
        values = (c.open, c.high, c.low, c.close)
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in values):
            raise GeometryError(f"candle_{i}_prices_must_be_finite")
        if min(values) <= 0 or c.high < max(c.open, c.close, c.low) or c.low > min(c.open, c.close, c.high):
            raise GeometryError(f"candle_{i}_invalid_ohlc")
        if c.volume is not None and (isinstance(c.volume, bool) or not isinstance(c.volume, (int, float)) or not math.isfinite(c.volume) or c.volume < 0):
            raise GeometryError(f"candle_{i}_invalid_volume")
        if not isinstance(c.volume_kind, str) or not c.volume_kind.strip():
            raise GeometryError(f"candle_{i}_volume_kind_must_be_nonempty_string")
        if previous is not None and dt <= previous:
            raise GeometryError("timestamps_must_be_strictly_increasing")
        previous = dt
    return rows


def confirmed_pivots(candles: Iterable[GeometryCandle], *, left: int = 2,
                     right: int = 2, as_of_index: int | None = None) -> tuple[PivotPoint, ...]:
    rows = validate_candles(candles)
    if any(isinstance(x, bool) or not isinstance(x, int) or x < 1 for x in (left, right)):
        raise GeometryError("pivot_windows_must_be_positive_integers")
    cutoff = len(rows) - 1 if as_of_index is None else as_of_index
    if isinstance(cutoff, bool) or not isinstance(cutoff, int) or cutoff < left + right or cutoff >= len(rows):
        raise GeometryError("invalid_as_of_index")
    found = []
    # A pivot is visible only once all right-hand confirmation bars have closed.
    for i in range(left, cutoff - right + 1):
        window = rows[i-left:i+right+1]
        highs, lows = [x.high for x in window], [x.low for x in window]
        if rows[i].high == max(highs) and highs.count(rows[i].high) == 1:
            found.append(PivotPoint("HIGH", i, i + right, rows[i].timestamp_utc, rows[i].high))
        if rows[i].low == min(lows) and lows.count(rows[i].low) == 1:
            found.append(PivotPoint("LOW", i, i + right, rows[i].timestamp_utc, rows[i].low))
    return tuple(sorted(found, key=lambda p: (p.confirmed_index, p.index, p.kind)))


def _line_id(symbol: str, timeframe: str, kind: str,
             anchors: Sequence[tuple[int, float]]) -> str:
    payload = json.dumps([symbol, timeframe, kind, list(anchors)], separators=(",", ":"), sort_keys=True)
    return "mgxgeo_" + hashlib.sha256(payload.encode()).hexdigest()[:20]


def build_trendline_candidates(candles: Iterable[GeometryCandle], *, symbol: str,
                               timeframe: str, as_of_index: int | None = None,
                               left: int = 2, right: int = 2,
                               max_anchor_gap: int = 250,
                               tolerance_fraction: float = 0.0015) -> tuple[GeometryLine, ...]:
    rows = validate_candles(candles)
    cutoff = len(rows) - 1 if as_of_index is None else as_of_index
    _validate_instrument_identity(symbol, timeframe)
    if isinstance(max_anchor_gap, bool) or not isinstance(max_anchor_gap, int) or max_anchor_gap < 1:
        raise GeometryError("max_anchor_gap_must_be_positive")
    tolerance_fraction = _validate_fraction(tolerance_fraction, field_name="tolerance_fraction")
    pivots = confirmed_pivots(rows, left=left, right=right, as_of_index=cutoff)
    output = []
    now = rows[cutoff].timestamp_utc
    for kind in ("LOW", "HIGH"):
        pts = [p for p in pivots if p.kind == kind]
        # Enumerate prior confirmed pivot pairs; no future bar is consulted.
        for a_idx in range(len(pts)):
            for b_idx in range(a_idx + 1, len(pts)):
                a, b = pts[a_idx], pts[b_idx]
                if b.index - a.index > max_anchor_gap:
                    continue
                slope = (b.price - a.price) / (b.index - a.index)
                intercept = a.price - slope * a.index
                touches = [p for p in pts if a.index <= p.index <= b.index and
                           abs(p.price - (intercept + slope*p.index)) / max(abs(p.price), 1e-12) <= tolerance_fraction]
                if len(touches) < 2:
                    continue
                anchors = ((a.index, a.price), (b.index, b.price))
                output.append(GeometryLine(
                    line_id=_line_id(symbol, timeframe, "SUPPORT" if kind == "LOW" else "RESISTANCE", anchors),
                    line_type="TRENDLINE_SUPPORT" if kind == "LOW" else "TRENDLINE_RESISTANCE",
                    symbol=symbol, timeframe=timeframe,
                    start_timestamp_utc=a.timestamp_utc, end_timestamp_utc=None,
                    anchor_points=anchors, slope_per_bar=slope, intercept_price=intercept,
                    created_at_utc=now, updated_at_utc=now,
                    metadata={"pivot_confirmation_index": str(b.confirmed_index),
                              "touch_count": str(len(touches)), "as_of_index": str(cutoff)},
                ))
    return tuple(output)


def detect_horizontal_zones(pivots: Iterable[PivotPoint], *, symbol: str,
                            timeframe: str, tolerance_fraction: float = 0.001) -> tuple[dict, ...]:
    _validate_instrument_identity(symbol, timeframe)
    tolerance_fraction = _validate_fraction(tolerance_fraction, field_name="tolerance_fraction")
    try:
        raw_points = tuple(pivots)
    except TypeError as exc:
        raise GeometryError("pivots_must_be_iterable") from exc
    for i, point in enumerate(raw_points):
        if not isinstance(point, PivotPoint):
            raise GeometryError(f"pivot_{i}_must_be_pivot_point")
        if point.kind not in {"HIGH", "LOW"}:
            raise GeometryError(f"pivot_{i}_kind_invalid")
        if (isinstance(point.index, bool) or not isinstance(point.index, int)
                or point.index < 0 or isinstance(point.confirmed_index, bool)
                or not isinstance(point.confirmed_index, int)
                or point.confirmed_index < point.index):
            raise GeometryError(f"pivot_{i}_indices_invalid")
        if (isinstance(point.price, bool) or not isinstance(point.price, (int, float))
                or not math.isfinite(point.price) or point.price <= 0):
            raise GeometryError(f"pivot_{i}_price_invalid")
        _utc(point.timestamp_utc)
    points = sorted(raw_points, key=lambda p: p.price)
    clusters: list[list[PivotPoint]] = []
    for p in points:
        if not clusters:
            clusters.append([p]); continue
        center = sum(x.price for x in clusters[-1]) / len(clusters[-1])
        if abs(p.price-center) / max(abs(center), 1e-12) <= tolerance_fraction:
            clusters[-1].append(p)
        else:
            clusters.append([p])
    zones = []
    for group in clusters:
        if len(group) < 2:
            continue
        price = sum(p.price for p in group) / len(group)
        zones.append({"zone_id": _line_id(symbol, timeframe, "HORIZONTAL", tuple((p.index,p.price) for p in group)),
                      "kind": "SUPPORT_RESISTANCE_CANDIDATE",
                      "lower": min(p.price for p in group), "upper": max(p.price for p in group),
                      "mid": price, "pivot_count": len(group),
                      "pivot_indices": tuple(p.index for p in group),
                      "is_trade_signal": False})
    return tuple(zones)


DEFAULT_FIBONACCI_RETRACEMENT_RATIOS = (0.0, 0.236, 0.382, 0.5, 0.618, 0.786, 1.0)
DEFAULT_FIBONACCI_EXTENSION_RATIOS = (1.272, 1.618, 2.0, 2.618)


def fibonacci_levels(start: PivotPoint, end: PivotPoint, *,
                     as_of_index: int | None = None,
                     retracement_ratios: Sequence[float] = DEFAULT_FIBONACCI_RETRACEMENT_RATIOS,
                     extension_ratios: Sequence[float] = DEFAULT_FIBONACCI_EXTENSION_RATIOS) -> tuple[dict, ...]:
    """Return point-in-time Fibonacci retracement/extension research levels.

    Anchors must be an earlier confirmed swing pivot followed by an opposite
    confirmed pivot. The caller's as-of bar cannot precede confirmation of the
    second pivot. Levels are descriptive only and never trade signals.
    """
    if not isinstance(start, PivotPoint) or not isinstance(end, PivotPoint):
        raise GeometryError("fibonacci_anchors_must_be_pivot_points")
    for name, point in (("start", start), ("end", end)):
        if point.kind not in {"HIGH", "LOW"}:
            raise GeometryError(f"fibonacci_{name}_pivot_kind_invalid")
        if (isinstance(point.index, bool) or not isinstance(point.index, int)
                or point.index < 0 or isinstance(point.confirmed_index, bool)
                or not isinstance(point.confirmed_index, int)
                or point.confirmed_index < point.index):
            raise GeometryError(f"fibonacci_{name}_pivot_indices_invalid")
        if (isinstance(point.price, bool) or not isinstance(point.price, (int, float))
                or not math.isfinite(point.price) or point.price <= 0):
            raise GeometryError(f"fibonacci_{name}_pivot_price_invalid")
        _utc(point.timestamp_utc)
    if start.kind == end.kind:
        raise GeometryError("fibonacci_anchors_must_be_opposite_pivot_kinds")
    if (end.index <= start.index or end.confirmed_index < start.confirmed_index
            or _utc(end.timestamp_utc) <= _utc(start.timestamp_utc)):
        raise GeometryError("fibonacci_anchors_must_be_chronological")
    cutoff = end.confirmed_index if as_of_index is None else as_of_index
    if isinstance(cutoff, bool) or not isinstance(cutoff, int) or cutoff < end.confirmed_index:
        raise GeometryError("fibonacci_as_of_precedes_anchor_confirmation")

    def checked_ratios(values: Sequence[float], *, extension: bool) -> tuple[float, ...]:
        if isinstance(values, (str, bytes)):
            raise GeometryError("fibonacci_ratios_must_be_numeric_sequence")
        try:
            ratios = tuple(values)
        except TypeError as exc:
            raise GeometryError("fibonacci_ratios_must_be_numeric_sequence") from exc
        if not ratios:
            return ()
        if any(isinstance(r, bool) or not isinstance(r, (int, float))
               or not math.isfinite(r)
               or (r <= 1 if extension else (r < 0 or r > 1))
               for r in ratios):
            raise GeometryError("fibonacci_ratio_out_of_range")
        if len(set(ratios)) != len(ratios):
            raise GeometryError("fibonacci_ratios_must_be_unique")
        return tuple(float(r) for r in ratios)

    retracements = checked_ratios(retracement_ratios, extension=False)
    extensions = checked_ratios(extension_ratios, extension=True)
    swing = end.price - start.price
    direction = "UP" if swing > 0 else "DOWN"
    output = []
    for family, ratios in (("RETRACEMENT", retracements), ("EXTENSION", extensions)):
        for ratio in ratios:
            price = (end.price - swing * ratio if family == "RETRACEMENT"
                     else end.price + swing * (ratio - 1.0))
            if not math.isfinite(price) or price <= 0:
                raise GeometryError("fibonacci_level_price_must_be_positive_finite")
            output.append({
                "family": family, "ratio": ratio, "price": price,
                "direction": direction,
                "start_pivot_index": start.index,
                "start_confirmed_index": start.confirmed_index,
                "end_pivot_index": end.index,
                "end_confirmed_index": end.confirmed_index,
                "as_of_index": cutoff,
                "is_trade_signal": False,
            })
    return tuple(output)


def score_geometry_line(evidence: ScoreEvidence) -> tuple[float | None, str, tuple[str, ...]]:
    """Weighted 100-point score; malformed inputs fail closed and missing dimensions stay explicit."""
    if not isinstance(evidence, ScoreEvidence):
        raise GeometryError("evidence_must_be_score_evidence")

    # Validate penalties before the missing-evidence return. Invalid caller input
    # must never be hidden merely because another score dimension is absent.
    penalties = evidence.penalties
    if (isinstance(penalties, bool) or not isinstance(penalties, (int, float))
            or not math.isfinite(penalties) or not 0 <= penalties <= 100):
        raise GeometryError("invalid_penalties")

    weights = (("valid_touches", 15), ("freshness", 10), ("reaction_strength", 15),
               ("mtf_confirmation", 15), ("liquidity_confluence", 15),
               ("volume_confirmation", 10), ("structure_confirmation", 10),
               ("historical_validity", 10))
    missing, total = [], 0.0
    for name, weight in weights:
        value = getattr(evidence, name)
        if value is None:
            missing.append(name)
            continue
        if (isinstance(value, bool) or not isinstance(value, (int, float))
                or not math.isfinite(value) or not 0 <= value <= 1):
            raise GeometryError(f"invalid_score_component:{name}")
        total += weight * float(value)
    if missing:
        return None, "INSUFFICIENT_DATA", tuple(missing)
    return round(max(0.0, total-float(penalties)), 2), "SCORED", ()


def classify_line_break(line: GeometryLine, candles: Iterable[GeometryCandle], *,
                        as_of_index: int | None = None, atr: float | None = None,
                        volume_baseline: float | None = None,
                        volume_baseline_kind: str | None = None) -> tuple[BreakoutState, tuple[str, ...]]:
    if not isinstance(line, GeometryLine):
        raise GeometryError("line_must_be_geometry_line")
    if not isinstance(line.line_type, str) or not (
            "SUPPORT" in line.line_type or "RESISTANCE" in line.line_type):
        raise GeometryError("line_type_must_define_support_or_resistance")
    if (isinstance(line.slope_per_bar, bool) or not isinstance(line.slope_per_bar, (int, float))
            or not math.isfinite(line.slope_per_bar)
            or isinstance(line.intercept_price, bool)
            or not isinstance(line.intercept_price, (int, float))
            or not math.isfinite(line.intercept_price)):
        raise GeometryError("line_equation_must_be_finite")
    if volume_baseline is not None and (
            isinstance(volume_baseline, bool)
            or not isinstance(volume_baseline, (int, float))
            or not math.isfinite(volume_baseline) or volume_baseline < 0):
        raise GeometryError("volume_baseline_must_be_finite_nonnegative_number")
    if volume_baseline_kind is not None and (
            not isinstance(volume_baseline_kind, str) or not volume_baseline_kind.strip()):
        raise GeometryError("volume_baseline_kind_must_be_nonempty_string")
    rows = validate_candles(candles)
    cutoff = len(rows)-1 if as_of_index is None else as_of_index
    if isinstance(cutoff, bool) or not isinstance(cutoff, int) or cutoff < 0 or cutoff >= len(rows):
        raise GeometryError("invalid_as_of_index")
    c = rows[cutoff]
    level = line.price_at(cutoff)
    crossed_up = c.high > level and c.close <= level
    crossed_down = c.low < level and c.close >= level
    if crossed_up or crossed_down:
        return BreakoutState.WICK_BREAK, ("wick_only_no_close_confirmation",)
    close_break = c.close > level if "SUPPORT" in line.line_type else c.close < level
    if not close_break:
        return BreakoutState.NONE, ()
    notes = ["close_beyond_geometry_line"]
    if atr is None or isinstance(atr, bool) or not isinstance(atr, (int,float)) or not math.isfinite(atr) or atr <= 0:
        return BreakoutState.CANDLE_CLOSE_BREAK, tuple(notes + ["atr_unavailable"])
    body = abs(c.close-c.open)
    if body >= 0.8*atr:
        notes.append("body_at_least_0_8_atr")
        if (c.volume is not None and volume_baseline is not None
                and volume_baseline_kind == c.volume_kind
                and c.volume_kind not in {"", "UNKNOWN"}
                and c.volume > volume_baseline):
            notes.append("volume_above_baseline_volume_semantics:" + c.volume_kind)
            return BreakoutState.VOLUME_CONFIRMED_BREAK, tuple(notes)
        if volume_baseline is not None:
            notes.append("volume_confirmation_unavailable_or_semantics_mismatch")
        return BreakoutState.STRONG_MOMENTUM_BREAK, tuple(notes)
    return BreakoutState.CANDLE_CLOSE_BREAK, tuple(notes)


def classify_breakout_lifecycle(line: GeometryLine, candles: Iterable[GeometryCandle], *,
                                as_of_index: int | None = None,
                                retest_tolerance_fraction: float = 0.0015,
                                max_retest_bars: int = 20) -> tuple[BreakoutState, tuple[str, ...]]:
    """Classify a confirmed close-break through its later retest/failure lifecycle.

    Only closed candles through as_of_index are examined. A close back across
    the line invalidates the breakout; a later wick test that closes on the
    breakout side confirms a retest. The result is research-only.
    """
    rows = validate_candles(candles)
    cutoff = len(rows) - 1 if as_of_index is None else as_of_index
    if isinstance(cutoff, bool) or not isinstance(cutoff, int) or cutoff < 1 or cutoff >= len(rows):
        raise GeometryError("invalid_as_of_index")
    tolerance = _validate_fraction(
        retest_tolerance_fraction, field_name="retest_tolerance_fraction"
    )
    if isinstance(max_retest_bars, bool) or not isinstance(max_retest_bars, int) or max_retest_bars < 1:
        raise GeometryError("max_retest_bars_must_be_positive_integer")
    # Reuse the canonical line and candle validation boundary.
    classify_line_break(line, rows, as_of_index=cutoff)
    is_support = "SUPPORT" in line.line_type
    break_index = None
    for i in range(1, cutoff + 1):
        previous_level = line.price_at(i - 1)
        current_level = line.price_at(i)
        crossed = (
            rows[i - 1].close <= previous_level and rows[i].close > current_level
            if is_support else
            rows[i - 1].close >= previous_level and rows[i].close < current_level
        )
        if crossed:
            break_index = i
    if break_index is None:
        return BreakoutState.NONE, ("no_confirmed_close_break_in_window",)

    retest_seen = False
    for i in range(break_index + 1, cutoff + 1):
        candle = rows[i]
        level = line.price_at(i)
        failed = candle.close <= level if is_support else candle.close >= level
        if failed:
            return BreakoutState.FAILED_BREAKOUT, (
                f"break_index:{break_index}", f"failure_index:{i}",
                "close_returned_across_breakout_line",
            )
        retested = (
            candle.low <= level * (1.0 + tolerance)
            if is_support else candle.high >= level * (1.0 - tolerance)
        )
        if retested:
            retest_seen = True

    age = cutoff - break_index
    if retest_seen:
        return BreakoutState.RETEST_CONFIRMED, (
            f"break_index:{break_index}", f"as_of_index:{cutoff}",
            "retest_touched_line_and_closed_on_breakout_side",
        )
    if age >= max_retest_bars:
        return BreakoutState.RETEST_EXPIRED, (
            f"break_index:{break_index}", f"age_bars:{age}",
            "retest_window_expired_without_confirmation",
        )
    return BreakoutState.RETEST_PENDING, (
        f"break_index:{break_index}", f"age_bars:{age}",
        "awaiting_retest_or_failure",
    )


STRATEGY_GEOMETRY_PROFILES = {
    "SCALPING": ("session_levels", "micro_trendlines", "spread_aware_zones", "liquidity_sweeps"),
    "DAY_TRADING": ("session_levels", "intraday_trendlines", "vwap", "liquidity_zones", "opening_ranges"),
    "SWING_TRADING": ("major_trendlines", "weekly_levels", "fibonacci_retracement", "channels", "mtf_confluence"),
    "POSITION_TRADING": ("monthly_levels", "major_trendlines", "regression_channels", "price_time_context"),
    "SMART_MONEY": ("bos_choch_mss", "order_blocks", "fvg", "equal_highs_lows", "premium_discount"),
    "ORDER_FLOW": ("volume_profile", "vwap", "liquidity_sweeps", "session_levels"),
    "BREAKOUT": ("range_boundaries", "breakout_retest", "atr", "volume_quality", "spread_cost"),
    "REVERSAL": ("major_levels", "failed_breakouts", "liquidity_sweeps", "momentum_divergence"),
    "TREND_FOLLOWING": ("major_trendlines", "channels", "moving_averages", "mtf_confluence"),
    "MEAN_REVERSION": ("statistical_bands", "vwap", "range_extremes", "volatility_regime"),
    "MOMENTUM": ("regression_slope", "atr_expansion", "breakout_quality", "mtf_confirmation"),
    "QUANTITATIVE": ("rolling_regression", "statistical_bands", "robustness_tests", "point_in_time_levels"),
}


def merge_auto_lines(existing: Iterable[GeometryLine], proposed: Iterable[GeometryLine]) -> tuple[GeometryLine, ...]:
    """Replace auto-generated identities only; manual/locked user geometry survives."""
    old = tuple(existing)
    new = {line.line_id: line for line in proposed}
    preserved = [line for line in old if line.source is LineSource.MANUAL or
                 line.metadata.get("locked", "false").lower() == "true"]
    preserved_ids = {line.line_id for line in preserved}
    return tuple(preserved + [line for key, line in new.items() if key not in preserved_ids])


def build_geometry_report(candles: Iterable[GeometryCandle], *, symbol: str,
                          timeframe: str, as_of_index: int | None = None) -> GeometryReport:
    rows = validate_candles(candles)
    cutoff = len(rows)-1 if as_of_index is None else as_of_index
    pivots = confirmed_pivots(rows, as_of_index=cutoff)
    lines = build_trendline_candidates(rows, symbol=symbol, timeframe=timeframe, as_of_index=cutoff)
    ordered = sorted(pivots, key=lambda p: (p.index, p.confirmed_index))
    fib = ()
    if ordered:
        end = ordered[-1]
        start = next((p for p in reversed(ordered[:-1]) if p.kind != end.kind), None)
        if start is not None:
            fib = fibonacci_levels(start, end, as_of_index=cutoff)
    return GeometryReport(symbol, timeframe, rows[cutoff].timestamp_utc, "PASS",
                           pivots, lines,
                           ("descriptive_candidates_only", "no_trade_signal",
                            "unimplemented_tool_families_are_not_synthesized"),
                           fibonacci=fib)
