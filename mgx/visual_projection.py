"""Read-only projection of canonical technical research into visual contracts.

This adapter consumes the same validated closed-bar ResearchRequest as MGX
technical capabilities. It produces chart annotations only; no signals/orders.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import math

from mgx.breakout_pullback import detect_breakouts, detect_pullbacks, detect_ranges
from mgx.market_structure import Candle, confirmed_pivots, detect_order_blocks, detect_trendlines
from mgx.orchestrator import ResearchRequest
from mgx.capability_adapters import _context
from mgx.market_data_quality.quality import validate_bars
from mgx.visual_contracts import (
    ChartOverlay, ChartViewSpec, EvidenceLink, VisualContractError,
)


def _utc(value: str) -> str:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise VisualContractError("chart_as_of_must_be_utc")
    return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _sha(value: object) -> str:
    encoded = json.dumps(value, sort_keys=True, ensure_ascii=False,
                         separators=(",", ":"), allow_nan=False, default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def build_chart_view_from_request(
    request: ResearchRequest, *, symbol: str, timeframe: str,
    display_timezone: str = "UTC", renderer_version: str = "1",
) -> ChartViewSpec:
    """Project validated closed bars and MGX geometry engines into a chart spec."""
    context = _context(request)
    rows = []
    for index, raw in enumerate(context.closed_bars):
        timestamp = raw.get("time")
        if isinstance(timestamp, bool) or not isinstance(timestamp, (int, float)) or not math.isfinite(float(timestamp)):
            raise VisualContractError(f"chart_bar_{index}_timestamp_invalid")
        dt = datetime.fromtimestamp(float(timestamp), tz=timezone.utc)
        rows.append(Candle(
            timestamp_utc=dt.isoformat().replace("+00:00", "Z"),
            open=raw["open"], high=raw["high"], low=raw["low"],
            close=raw["close"], volume=raw.get("volume", 0.0),
        ))
    candles = tuple(rows)
    if len(candles) < 5:
        raise VisualContractError("chart_requires_at_least_five_closed_bars")
    cutoff = _utc(request.as_of_utc)
    cutoff_dt = datetime.fromisoformat(cutoff.replace("Z", "+00:00"))
    quality = validate_bars(
        context.closed_bars,
        as_of=cutoff_dt,
        max_age_seconds=context.market_data_max_age_seconds,
        expected_interval_seconds=context.expected_interval_seconds,
    )
    if not quality.valid:
        raise VisualContractError("chart_market_data_quality_rejected:" + ",".join(quality.errors))
    if candles[-1].timestamp_utc > cutoff:
        raise VisualContractError("chart_contains_bar_after_as_of_cutoff")

    pivots = confirmed_pivots(candles)
    trendlines = detect_trendlines(candles)
    blocks = detect_order_blocks(candles, as_of_index=len(candles)-1)
    breakouts = detect_breakouts(candles, as_of_index=len(candles)-1)
    pullbacks = detect_pullbacks(candles, as_of_index=len(candles)-1)
    ranges = detect_ranges(candles, as_of_index=len(candles)-1)

    dataset_hash = _sha({"dataset_id": context.market_dataset_id, "closed_bars": context.closed_bars})
    evidence_id = "ev-market-structure"
    evidence = EvidenceLink(
        evidence_id=evidence_id,
        source_id=context.market_source_id,
        dataset_hash=dataset_hash,
        engine_id="market-structure",
        engine_version="1",
        quality_status="VALID",
        as_of_utc=cutoff,
        record_ids=tuple(f"bar-{i}" for i in range(len(candles))),
    )
    overlays = []

    def add(kind, status, geometry, suffix, confirmed_at=None, invalidation=None):
        overlays.append(ChartOverlay(
            overlay_id=f"{kind.lower()}-{suffix}",
            overlay_type=kind,
            status=status,
            source_engine="market-structure",
            engine_version="1",
            evidence_ids=(evidence_id,),
            geometry=geometry,
            created_at_utc=cutoff,
            confirmed_at_utc=confirmed_at,
            invalidation=invalidation,
            confidence_state="UNSCORED",
        ))

    for index, pivot in enumerate(pivots):
        confirmed_at = candles[pivot.confirmed_index].timestamp_utc
        add("PIVOT", "CONFIRMED", {
            "kind": pivot.kind, "index": pivot.index, "price": pivot.price,
            "confirmed_index": pivot.confirmed_index,
        }, f"{pivot.kind}-{pivot.index}", confirmed_at)

    for index, line in enumerate(trendlines):
        a, b = line["anchor_indices"]
        ca, cb = line["anchor_confirmed_indices"]
        add("TRENDLINE", "CONFIRMED" if line["validated_by_third_touch"] else "CANDIDATE", {
            "kind": line["kind"], "anchor_indices": list(line["anchor_indices"]),
            "anchor_prices": [candles[a].low if line["kind"] == "support" else candles[a].high,
                              candles[b].low if line["kind"] == "support" else candles[b].high],
            "slope_per_candle": line["slope_per_candle"],
            "touch_count": line["touch_count"], "touch_indices": list(line["touch_indices"]),
            "validated_by_third_touch": line["validated_by_third_touch"],
        }, str(index), candles[cb].timestamp_utc,
           "third_touch_validation_not_met" if not line["validated_by_third_touch"] else None)

    for item in blocks:
        add("ORDER_BLOCK", {
            "unmitigated": "CONFIRMED", "mitigated": "EXPIRED", "invalidated": "BROKEN"
        }.get(item["status"], "UNKNOWN"), {
            "kind": item["kind"], "origin_index": item["origin_index"],
            "displacement_index": item["displacement_index"],
            "zone_low": item["zone_low"], "zone_high": item["zone_high"],
            "swing_index": item["swing_index"],
        }, f'{item["kind"]}-{item["displacement_index"]}',
           candles[item["displacement_index"]].timestamp_utc,
           "close_beyond_zone_boundary" if item["status"] == "invalidated" else None)

    for item in breakouts:
        status = {"fake_breakout": "REJECTED",
                  "breakout_retest_confirmed": "CONFIRMED",
                  "breakout_provisional": "CANDIDATE"}.get(item["status"], "UNKNOWN")
        add("BREAKOUT", status, {
            "direction": item["direction"], "index": item["index"],
            "boundary": item["boundary"], "prior_range_high": item["prior_range_high"],
            "prior_range_low": item["prior_range_low"],
            "followup_bars_observed": item["followup_bars_observed"],
            "retest_index": item["retest_index"],
        }, str(item["index"]), candles[item["index"]].timestamp_utc,
           "close_returned_inside_prior_range" if status == "REJECTED" else None)

    for item in pullbacks:
        add("RETEST", "CONFIRMED", {
            "direction": item["direction"], "breakout_index": item["breakout_index"],
            "retest_index": item["retest_index"], "boundary": item["boundary"],
        }, str(item["retest_index"]), candles[item["retest_index"]].timestamp_utc)

    for item in ranges:
        add("RANGE", "CONFIRMED" if item["status"] == "inside" else "BROKEN", {
            "start_index": item["start_index"], "end_index": item["end_index"],
            "ceiling": item["ceiling"], "floor": item["floor"],
            "width_fraction": item["width_fraction"],
            "upper_touches": item["upper_touches"], "lower_touches": item["lower_touches"],
        }, str(item["start_index"]), candles[item["end_index"]].timestamp_utc,
           "last_close_outside_range" if item["status"] != "inside" else None)

    return ChartViewSpec(
        symbol=symbol,
        timeframe=timeframe,
        dataset_id=context.market_dataset_id,
        dataset_hash=dataset_hash,
        as_of_utc=cutoff,
        display_timezone=display_timezone,
        engine_versions={"market-structure": "1", "breakout-pullback": "1"},
        overlays=tuple(overlays),
        evidence=(evidence,),
        renderer_version=renderer_version,
    )
