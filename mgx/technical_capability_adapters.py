"""Deterministic technical and market-structure adapters for the single MGXCore.

Consumes only the validated, operator-supplied closed-bar snapshot already carried
by MarketResearchContext. Outputs descriptive evidence, never trade signals.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import math

from mgx.market_data_quality.quality import validate_bars
from mgx.chart_geometry import GeometryCandle, build_geometry_report
from mgx.breakout_pullback import detect_breakouts, detect_pullbacks, detect_ranges
from mgx.market_regime import classify_market_regime
from mgx.market_structure import (
    Candle, confirmed_pivots, detect_order_blocks, detect_trendlines,
    detect_structure_breaks, detect_fair_value_gaps,
)
from mgx.technical_indicators import calculate_technical_indicators
from mgx.orchestrator import CapabilityBinding, ResearchRequest
from mgx.think_tank import EvidencePacket, Stance
from mgx.capability_adapters import MarketResearchContext, _context


def _candles(request: ResearchRequest) -> tuple[Candle, ...]:
    context = _context(request)
    rows = []
    for index, raw in enumerate(context.closed_bars):
        timestamp = raw.get("time")
        if isinstance(timestamp, bool) or not isinstance(timestamp, (int, float)) or not math.isfinite(float(timestamp)):
            raise ValueError(f"technical_bar_{index}_timestamp_invalid")
        dt = datetime.fromtimestamp(float(timestamp), tz=timezone.utc)
        volume = raw.get("volume", raw.get("tick_volume", 0.0))
        if (isinstance(volume, bool) or not isinstance(volume, (int, float))
                or not math.isfinite(float(volume)) or volume < 0):
            raise ValueError(f"technical_bar_{index}_volume_invalid")
        rows.append(Candle(
            timestamp_utc=dt.isoformat().replace("+00:00", "Z"),
            open=raw["open"], high=raw["high"], low=raw["low"],
            close=raw["close"], volume=float(volume),
        ))
    return tuple(rows)


def _build_chart_geometry(request: ResearchRequest, candles: tuple[Candle, ...]):
    """Build symbol/timeframe-bound geometry only when the operator supplied timeframe."""
    context = _context(request)
    timeframe = context.timeframe
    if timeframe is None:
        return None
    if not isinstance(timeframe, str) or not timeframe.strip():
        raise ValueError("technical_timeframe_invalid")
    geometry_candles = tuple(GeometryCandle(
        timestamp_utc=c.timestamp_utc, open=c.open, high=c.high, low=c.low,
        close=c.close, volume=c.volume, volume_kind="BROKER_TICK",
    ) for c in candles)
    report = build_geometry_report(
        geometry_candles, symbol=request.instrument_id,
        timeframe=timeframe.strip(), as_of_index=len(geometry_candles) - 1,
    )
    if report.is_trade_signal or report.data_quality != "PASS":
        raise ValueError("chart_geometry_output_must_remain_descriptive_and_valid")
    return report


def _digest(value: object) -> str:
    payload = json.dumps(value, sort_keys=True, ensure_ascii=False,
                         separators=(",", ":"), default=str, allow_nan=False)
    return "sha256:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _technical_packets(request: ResearchRequest) -> tuple[EvidencePacket, EvidencePacket]:
    context = _context(request)
    try:
        as_of = datetime.fromisoformat(request.as_of_utc.replace("Z", "+00:00"))
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError("technical_request_asof_invalid") from exc
    if as_of.tzinfo is None or as_of.utcoffset() is None:
        raise ValueError("technical_request_asof_must_be_timezone_aware")
    quality = validate_bars(
        context.closed_bars,
        as_of=as_of.astimezone(timezone.utc),
        max_age_seconds=context.market_data_max_age_seconds,
        expected_interval_seconds=context.expected_interval_seconds,
        require_volume=True,
    )
    if not quality.valid:
        raise ValueError("technical_market_data_quality_failed:" + ",".join(quality.errors))
    candles = _candles(request)
    geometry = _build_chart_geometry(request, candles)
    pivots = confirmed_pivots(candles)
    indicators = calculate_technical_indicators(candles, pivots)
    if indicators.indicator_status != "AVAILABLE":
        raise ValueError("technical_indicator_history_insufficient")
    trendlines = detect_trendlines(candles)
    order_blocks = detect_order_blocks(candles, as_of_index=len(candles) - 1)
    breakouts = detect_breakouts(candles, as_of_index=len(candles) - 1)
    pullbacks = detect_pullbacks(candles, as_of_index=len(candles) - 1)
    ranges = detect_ranges(candles, as_of_index=len(candles) - 1)
    structure_breaks = detect_structure_breaks(candles, as_of_index=len(candles) - 1)
    fair_value_gaps = detect_fair_value_gaps(candles, as_of_index=len(candles) - 1)
    regime = classify_market_regime(candles) if len(candles) >= 30 else None
    if any(item.get("is_trade_signal") is not False for item in order_blocks):
        raise ValueError("market_structure_output_must_remain_descriptive")
    if any(item.get("is_trade_signal") is not False for item in trendlines):
        raise ValueError("trendline_output_must_remain_descriptive")
    if any(item.get("is_trade_signal") is not False for item in breakouts + pullbacks + ranges + structure_breaks + fair_value_gaps):
        raise ValueError("market_structure_output_must_remain_descriptive")
    if regime is not None and (regime.is_trade_signal or regime.execution_allowed):
        raise ValueError("market_regime_output_must_remain_descriptive")
    candle_digest = _digest({
        "dataset_id": context.market_dataset_id,
        "bars": context.closed_bars,
    })
    structure_digest = _digest({
        "candle_digest": candle_digest,
        "pivots": pivots,
        "trendlines": trendlines,
        "order_blocks": order_blocks,
        "breakouts_fakeouts": breakouts,
        "pullbacks_retests": pullbacks,
        "ranges": ranges,
        "bos_choch_events": structure_breaks,
        "fair_value_gaps": fair_value_gaps,
        "market_regime": regime if regime is not None else "INSUFFICIENT_HISTORY",
        "chart_geometry": geometry if geometry is not None else "UNAVAILABLE_TIMEFRAME_NOT_PROVIDED",
    })
    technical_digest = _digest({
        "candle_digest": candle_digest,
        "indicators": indicators,
    })
    common = dict(
        source_ids=(context.market_source_id,),
        as_of_utc=request.as_of_utc,
        quality_status="PASS",
        stance=Stance.NO_VIEW,
    )
    structure = EvidencePacket(
        packet_id=f"{request.request_id}:market-structure",
        department_id="D01",
        specialist_role_id="T04",
        evidence_ids=(structure_digest,),
        dataset_id=context.market_dataset_id,
        limitations=("order_blocks_trendlines_breakouts_fakeouts_pullbacks_and_ranges_are_research_only",
                     "breakout_fakeout_and_retest_classification_requires_followup_closed_bars",
                     f"confirmed_bos_choch_events:{len(structure_breaks)}",
                     f"fair_value_gap_candidates:{len(fair_value_gaps)}",
                     "first_directional_structure_break_bootstraps_as_bos;opposite_break_is_choch",
                     "market_regime_is_heuristic_and_requires_30_closed_bars",
                     "pivots_are_confirmed_only_after_right_window",
                     f"validated_closed_bars:{quality.rows}",
                     f"market_data_age_seconds:{quality.age_seconds}",
                     f"market_data_gap_count:{quality.gap_count}",
                     (f"chart_geometry:{geometry.timeframe}:pivots={len(geometry.pivots)}:trendlines={len(geometry.lines)}:fibonacci={len(geometry.fibonacci)}"
                      if geometry is not None else "chart_geometry_unavailable:explicit_timeframe_required")),
        **common,
    )
    technical = EvidencePacket(
        packet_id=f"{request.request_id}:technical-indicators",
        department_id="D06",
        specialist_role_id="T05",
        evidence_ids=(technical_digest,),
        dataset_id=context.market_dataset_id,
        limitations=(indicators.volume_status,
                     "ATR_uses_simple_average_true_range",
                     "RSI_and_Fibonacci_are_descriptive_not_trade_signals"),
        **common,
    )
    return structure, technical


def _market_structure(request: ResearchRequest) -> EvidencePacket:
    return _technical_packets(request)[0]


def _technical_indicators(request: ResearchRequest) -> EvidencePacket:
    return _technical_packets(request)[1]


def build_technical_capabilities() -> tuple[CapabilityBinding, ...]:
    return (
        CapabilityBinding("market_structure_research", "D01", _market_structure),
        CapabilityBinding("technical_indicator_research", "D06", _technical_indicators),
    )
