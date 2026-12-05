"""Deterministic technical hypotheses from persisted, fused OHLC evidence.

This module discovers confirmed swing-break research hypotheses only. It does
not calculate entries, stops, targets, probability, trade scores or permissions.
Every emitted hypothesis remains subject to analyst counter-evidence, MIEDS,
financial, account-risk and prop-rule gates.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import math
from typing import Mapping

from mgx.gfimac import DataRecord
from mgx.market_structure import Candle, MarketStructureError, confirmed_pivots, validate_candles
from mgx.persisted_evidence_intake import PersistedEvidenceSnapshot


class HypothesisGenerationError(ValueError):
    """Persisted OHLC evidence cannot safely produce a research hypothesis."""


@dataclass(frozen=True)
class StructureHypothesis:
    hypothesis_id: str
    instrument_id: str
    asset_class: str
    market_scope: str
    timeframe: str
    direction: str
    setup_type: str
    as_of_utc: str
    break_time_utc: str
    broken_swing_price: float
    pivot_time_utc: str
    pivot_price: float
    supporting_record_ids: tuple[str, ...]
    counter_evidence_record_ids: tuple[str, ...]
    invalidation_condition: str
    disposition: str = "HYPOTHESIS_FOR_HUMAN_REVIEW"
    score: None = None
    entry_map: None = None
    is_trade_signal: bool = False
    execution_allowed: bool = False


@dataclass(frozen=True)
class HypothesisGenerationReport:
    instrument_id: str
    timeframe: str | None
    as_of_utc: str
    input_record_count: int
    confirmed_pivot_count: int
    hypotheses: tuple[StructureHypothesis, ...]
    status: str
    reasons: tuple[str, ...]
    human_review_required: bool = True
    execution_allowed: bool = False


def _utc(value: str, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise HypothesisGenerationError(f"{field}_required")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HypothesisGenerationError(f"{field}_invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise HypothesisGenerationError(f"{field}_must_be_utc")
    return parsed.astimezone(timezone.utc)


def _canonical_time(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _ohlc_record(record: DataRecord, snapshot: PersistedEvidenceSnapshot) -> tuple[Candle, str]:
    if not isinstance(record.value, Mapping):
        raise HypothesisGenerationError("ohlc_record_value_must_be_mapping")
    timeframe = record.confidence_metadata.get("timeframe")
    if not isinstance(timeframe, str) or not timeframe.strip():
        raise HypothesisGenerationError("ohlc_record_timeframe_required")
    required = ("open", "high", "low", "close")
    if any(key not in record.value for key in required):
        raise HypothesisGenerationError("ohlc_record_missing_price_field")
    values = [record.value[key] for key in required]
    volume = record.value.get("volume", 0.0)
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)) for v in values + [volume]):
        raise HypothesisGenerationError("ohlc_record_values_must_be_finite_numbers")
    candle = Candle(
        timestamp_utc=record.event_time_utc,
        open=float(record.value["open"]),
        high=float(record.value["high"]),
        low=float(record.value["low"]),
        close=float(record.value["close"]),
        volume=float(volume),
    )
    return candle, timeframe


def generate_structure_hypotheses(
    snapshot: PersistedEvidenceSnapshot,
    *,
    pivot_left: int = 2,
    pivot_right: int = 2,
) -> HypothesisGenerationReport:
    """Discover BOS hypotheses only from a clean persisted OHLC snapshot.

    One record must represent one candle. Duplicate timestamps are rejected
    rather than silently selecting a preferred provider. The full input series
    is bounded by the snapshot cutoff, and each swing must have been confirmed
    strictly before the breakout candle.
    """
    if not isinstance(snapshot, PersistedEvidenceSnapshot):
        raise HypothesisGenerationError("persisted_evidence_snapshot_required")
    if snapshot.disposition != "READY_FOR_ANALYST_ASSEMBLY":
        raise HypothesisGenerationError("persisted_evidence_snapshot_not_ready")
    if snapshot.execution_allowed or not snapshot.human_review_required:
        raise HypothesisGenerationError("snapshot_authority_invariant_failed")
    if snapshot.fusion is None or snapshot.fusion.status != "VALID":
        raise HypothesisGenerationError("clean_gfimac_fusion_required")
    if snapshot.fusion.warning_record_ids or snapshot.fusion.rejected_record_ids or snapshot.fusion.conflicts:
        raise HypothesisGenerationError("gfimac_warnings_rejections_or_conflicts_present")
    record_ids = tuple(row.record_id for row in snapshot.records)
    if len(record_ids) != len(set(record_ids)) or set(record_ids) != set(snapshot.record_ids):
        raise HypothesisGenerationError("snapshot_record_manifest_mismatch")
    if set(snapshot.fusion.accepted_record_ids) != set(record_ids):
        raise HypothesisGenerationError("all_snapshot_records_must_be_gfimac_accepted")

    cutoff = _utc(snapshot.as_of_utc, "snapshot_as_of_utc")
    selected = []
    timeframes = set()
    for record in snapshot.records:
        if not isinstance(record, DataRecord):
            raise HypothesisGenerationError("snapshot_contains_non_data_record")
        if (record.symbol != snapshot.symbol or record.asset_class != snapshot.asset_class
                or record.market_scope != snapshot.market_scope or record.category != "ohlc_candles"):
            raise HypothesisGenerationError("snapshot_contains_nonmatching_ohlc_record")
        event = _utc(record.event_time_utc, "record_event_time_utc")
        if event > cutoff:
            raise HypothesisGenerationError("future_ohlc_record_after_snapshot_cutoff")
        candle, timeframe = _ohlc_record(record, snapshot)
        selected.append((candle, record.record_id))
        timeframes.add(timeframe)
    if not selected:
        raise HypothesisGenerationError("persisted_ohlc_candles_required")
    if len(timeframes) != 1:
        raise HypothesisGenerationError("one_timeframe_per_hypothesis_run_required")

    selected.sort(key=lambda item: _utc(item[0].timestamp_utc, "candle_timestamp_utc"))
    timestamps = [_utc(item[0].timestamp_utc, "candle_timestamp_utc") for item in selected]
    if len(timestamps) != len(set(timestamps)):
        raise HypothesisGenerationError("duplicate_ohlc_candle_timestamp")
    candles = tuple(item[0] for item in selected)
    ids_by_index = tuple(item[1] for item in selected)
    try:
        rows = validate_candles(candles)
        pivots = confirmed_pivots(rows, left=pivot_left, right=pivot_right)
    except MarketStructureError as exc:
        raise HypothesisGenerationError("ohlc_structure_validation_failed") from exc

    hypotheses = []
    for index in range(1, len(rows)):
        previous, current = rows[index - 1], rows[index]
        eligible = tuple(p for p in pivots if p.confirmed_index < index)
        crossed = []
        for pivot in eligible:
            if pivot.kind == "high" and previous.close <= pivot.price < current.close:
                crossed.append(("BUY", pivot))
            elif pivot.kind == "low" and previous.close >= pivot.price > current.close:
                crossed.append(("SELL", pivot))
        if not crossed:
            continue
        # Select the nearest confirmed barrier crossed by this candle.
        direction, pivot = max(
            (item for item in crossed if item[0] == "BUY"),
            key=lambda item: item[1].price,
            default=(None, None),
        )
        if pivot is None:
            direction, pivot = min(
                (item for item in crossed if item[0] == "SELL"),
                key=lambda item: item[1].price,
                default=(None, None),
            )
        if pivot is None:
            continue
        supporting = tuple(dict.fromkeys((
            ids_by_index[pivot.index],
            ids_by_index[pivot.confirmed_index],
            ids_by_index[index],
        )))
        break_time = _canonical_time(_utc(current.timestamp_utc, "break_time_utc"))
        pivot_time = _canonical_time(_utc(rows[pivot.index].timestamp_utc, "pivot_time_utc"))
        identity = {
            "instrument_id": snapshot.symbol,
            "market_scope": snapshot.market_scope,
            "timeframe": next(iter(timeframes)),
            "direction": direction,
            "break_time_utc": break_time,
            "supporting_record_ids": supporting,
            "structure_type": "CONFIRMED_SWING_BREAK",
        }
        hypothesis_id = "th-" + hashlib.sha256(
            json.dumps(identity, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        ).hexdigest()[:24]
        hypotheses.append(StructureHypothesis(
            hypothesis_id=hypothesis_id,
            instrument_id=snapshot.symbol,
            asset_class=snapshot.asset_class,
            market_scope=snapshot.market_scope,
            timeframe=next(iter(timeframes)),
            direction=direction,
            setup_type="CONFIRMED_SWING_BREAK",
            as_of_utc=_canonical_time(cutoff),
            break_time_utc=break_time,
            broken_swing_price=float(pivot.price),
            pivot_time_utc=pivot_time,
            pivot_price=float(pivot.price),
            supporting_record_ids=supporting,
            counter_evidence_record_ids=(),
            invalidation_condition=(
                "subsequent_close_back_below_broken_swing"
                if direction == "BUY" else
                "subsequent_close_back_above_broken_swing"
            ),
        ))

    output = tuple(hypotheses)
    return HypothesisGenerationReport(
        instrument_id=snapshot.symbol,
        timeframe=next(iter(timeframes)),
        as_of_utc=_canonical_time(cutoff),
        input_record_count=len(rows),
        confirmed_pivot_count=len(pivots),
        hypotheses=output,
        status="HYPOTHESES_FOR_HUMAN_REVIEW" if output else "NO_CONFIRMED_BREAK",
        reasons=() if output else ("no_confirmed_swing_break_in_available_series",),
    )
