"""Freshness-aware technical reports from explicitly supplied closed OHLC bars."""
from __future__ import annotations
from datetime import datetime, timezone
import math
from typing import Any, Mapping, Sequence
from mgx.chart_geometry import GeometryCandle, build_geometry_report, detect_horizontal_zones, confirmed_pivots
from mgx.candlestick_patterns import detect_candlestick_patterns
from mgx.market_structure import Candle as StructureCandle, detect_order_blocks, detect_structure_breaks

def _utc(value: str, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field}_required")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field}_invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field}_must_be_timezone_aware")
    return parsed.astimezone(timezone.utc)

def _candle(row: Mapping[str, Any], index: int) -> GeometryCandle:
    if not isinstance(row, Mapping):
        raise ValueError(f"candle_{index}_must_be_object")
    required = {"timestamp_utc", "open", "high", "low", "close"}
    if not required.issubset(row):
        raise ValueError(f"candle_{index}_missing_required_fields")
    if set(row) - (required | {"volume", "volume_kind"}):
        raise ValueError(f"candle_{index}_unsupported_fields")
    prices = {}
    for key in ("open", "high", "low", "close"):
        value = row[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError(f"candle_{index}_{key}_must_be_finite_number")
        prices[key] = float(value)
    volume = row.get("volume")
    if volume is not None and (isinstance(volume, bool) or not isinstance(volume, (int, float)) or not math.isfinite(volume) or volume < 0):
        raise ValueError(f"candle_{index}_volume_invalid")
    kind = row.get("volume_kind", "UNKNOWN")
    if not isinstance(kind, str) or not kind.strip():
        raise ValueError(f"candle_{index}_volume_kind_invalid")
    _utc(row["timestamp_utc"], f"candle_{index}_timestamp_utc")
    return GeometryCandle(row["timestamp_utc"], prices["open"], prices["high"], prices["low"], prices["close"], volume, kind)

def build_live_technical_report(*, symbol: str, timeframe: str,
    candles: Sequence[Mapping[str, Any]], as_of_utc: str,
    max_candle_age_seconds: int = 7200, closed_candles_only: bool = False) -> dict[str, Any]:
    """Build a point-in-time geometry report from closed OHLC candles only."""
    now = _utc(as_of_utc, "as_of_utc")
    if not isinstance(symbol, str) or not symbol.strip():
        raise ValueError("symbol_required")
    if not isinstance(timeframe, str) or not timeframe.strip():
        raise ValueError("timeframe_required")
    if isinstance(max_candle_age_seconds, bool) or not isinstance(max_candle_age_seconds, int) or not 1 <= max_candle_age_seconds <= 604800:
        raise ValueError("max_candle_age_seconds_out_of_range")
    if closed_candles_only is not True:
        raise ValueError("closed_candles_only_must_be_true")
    if isinstance(candles, (str, bytes)) or not isinstance(candles, Sequence):
        raise ValueError("candles_must_be_sequence")
    rows = tuple(_candle(row, i) for i, row in enumerate(candles))
    geometry = build_geometry_report(rows, symbol=symbol, timeframe=timeframe)
    last_time = _utc(rows[-1].timestamp_utc, "last_candle_timestamp")
    age = (now - last_time).total_seconds()
    if age < 0:
        raise ValueError("last_candle_is_in_future")
    pivots = confirmed_pivots(rows)
    zones = detect_horizontal_zones(pivots, symbol=symbol, timeframe=timeframe)
    patterns = detect_candlestick_patterns(rows)
    structure_rows = tuple(
        StructureCandle(
            timestamp_utc=row.timestamp_utc,
            open=row.open,
            high=row.high,
            low=row.low,
            close=row.close,
            volume=float(row.volume) if row.volume is not None else 0.0,
        )
        for row in rows
    )
    order_blocks = detect_order_blocks(structure_rows)
    structure_breaks = detect_structure_breaks(structure_rows)
    fresh = age <= max_candle_age_seconds
    return {
        "report_type": "MGX_LOCAL_OHLC_TECHNICAL_REPORT",
        "generated_at_utc": now.isoformat().replace("+00:00", "Z"),
        "symbol": symbol, "timeframe": timeframe,
        "data_source": "CALLER_SUPPLIED_LOCAL_CLOSED_OHLC",
        "data_quality": "VALID" if fresh else "STALE",
        "candle_count": len(rows),
        "last_closed_candle_utc": last_time.isoformat().replace("+00:00", "Z"),
        "last_candle_age_seconds": round(age, 3),
        "trend": "NOT_ASSESSED_BY_GEOMETRY_ENGINE",
        "pivots": [{"kind": p.kind, "index": p.index, "confirmed_index": p.confirmed_index,
                    "timestamp_utc": p.timestamp_utc, "price": p.price} for p in pivots],
        "trendlines": [{"line_id": line.line_id, "type": line.line_type, "status": line.status.value,
                        "anchor_points": list(line.anchor_points), "slope_per_bar": line.slope_per_bar,
                        "intercept_price": line.intercept_price} for line in geometry.lines],
        "support_resistance_candidates": list(zones),
        "order_block_candidates": list(order_blocks),
        "order_block_candidate_count": len(order_blocks),
        "structure_break_events": list(structure_breaks),
        "structure_break_event_count": len(structure_breaks),
        "candlestick_patterns": list(patterns),
        "candlestick_pattern_count": len(patterns),
        "analysis_state": "READY_FOR_REVIEW" if fresh else "WAIT_STALE_OHLC",
        "trade_signal": "NO_TRADE", "execution_allowed": False, "is_trade_signal": False,
        "limitations": [
            "Only caller-supplied closed candles are analyzed; no feed or scheduler is connected.",
            "The caller must prove candle closure and symbol/timeframe identity.",
            "Trend classification, Fibonacci, FVG, news and account risk are not assessed.",
            "Order blocks and BOS/CHoCH are point-in-time research candidates, not validated trade setups.",
            "Detected lines, zones and order blocks are descriptive candidates, not entry instructions."
        ]
    }
