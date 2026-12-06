"""Deterministic, research-only hypotheses from confirmed market structure.

Consumes caller-supplied historical candles with explicit persisted provenance.
It does not invent prices, entry plans, probabilities, risk approvals or orders.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
from typing import Iterable

from mgx.market_structure import Candle, MarketStructureError, detect_order_blocks, validate_candles


class StructuralHypothesisError(ValueError):
    """Invalid structural hypothesis request or provenance."""


@dataclass(frozen=True)
class StructuralHypothesis:
    hypothesis_id: str
    instrument_id: str
    timeframe: str
    side_bias: str
    status: str
    as_of_utc: str
    displacement_time_utc: str
    origin_time_utc: str
    zone_low: float
    zone_high: float
    supporting_source_ids: tuple[str, ...]
    supporting_evidence_ids: tuple[str, ...]
    counter_structure_refs: tuple[str, ...]
    structure_ref: str
    explanation: str
    score: None = None
    entry_map: None = None
    is_trade_signal: bool = False
    human_review_required: bool = True
    execution_allowed: bool = False


@dataclass(frozen=True)
class StructuralHypothesisReport:
    instrument_id: str
    timeframe: str
    dataset_id: str
    dataset_hash: str
    as_of_index: int
    as_of_utc: str
    hypotheses: tuple[StructuralHypothesis, ...]
    rejected_structure_count: int
    limitations: tuple[str, ...]
    human_review_required: bool = True
    execution_allowed: bool = False


def _identity(value: str, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise StructuralHypothesisError(field + "_required")
    return value.strip()


def _unique_ids(values: tuple[str, ...], field: str) -> tuple[str, ...]:
    if (not isinstance(values, tuple) or not values
            or any(not isinstance(item, str) or not item.strip() for item in values)
            or len(values) != len(set(values))):
        raise StructuralHypothesisError(field + "_must_be_nonempty_unique_tuple")
    return tuple(sorted(values))


def _validate_candle_evidence_manifest(
    rows: tuple[Candle, ...],
    manifest: tuple[dict, ...],
    *,
    dataset_id: str,
    instrument_id: str,
    timeframe: str,
    dataset_hash: str,
    source_ids: tuple[str, ...],
    evidence_ids: tuple[str, ...],
) -> tuple[str, ...]:
    """Bind every supplied candle to one ordered, content-addressed evidence row.

    This proves internal consistency of the caller-provided manifest only. It
    does not authenticate the manifest against SQLite/GFIMAC or a provider.
    """
    if not isinstance(manifest, tuple) or len(manifest) != len(rows):
        raise StructuralHypothesisError("candle_manifest_must_cover_every_candle")
    required = {"record_id", "source_id", "timestamp_utc", "open", "high", "low", "close", "volume"}
    record_ids = []
    manifest_rows = []
    manifest_sources = set()
    for index, (candle, item) in enumerate(zip(rows, manifest)):
        if not isinstance(item, dict) or set(item) != required:
            raise StructuralHypothesisError("candle_manifest_schema_invalid")
        record_id = _identity(item["record_id"], "candle_record_id")
        source_id = _identity(item["source_id"], "candle_source_id")
        if item["timestamp_utc"] != candle.timestamp_utc:
            raise StructuralHypothesisError("candle_manifest_timestamp_mismatch")
        for field in ("open", "high", "low", "close", "volume"):
            value = item[field]
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise StructuralHypothesisError("candle_manifest_numeric_value_invalid")
            if float(value) != float(getattr(candle, field)):
                raise StructuralHypothesisError("candle_manifest_ohlcv_mismatch")
        record_ids.append(record_id)
        manifest_sources.add(source_id)
        manifest_rows.append({
            "record_id": record_id, "source_id": source_id,
            "timestamp_utc": candle.timestamp_utc,
            "open": float(candle.open), "high": float(candle.high),
            "low": float(candle.low), "close": float(candle.close),
            "volume": float(candle.volume),
        })
    if len(record_ids) != len(set(record_ids)):
        raise StructuralHypothesisError("candle_record_ids_must_be_unique")
    if tuple(sorted(manifest_sources)) != tuple(sorted(source_ids)):
        raise StructuralHypothesisError("candle_manifest_source_ids_mismatch")
    if tuple(sorted(record_ids)) != tuple(sorted(evidence_ids)):
        raise StructuralHypothesisError("candle_manifest_evidence_ids_mismatch")
    payload = {
        "dataset_id": dataset_id, "instrument_id": instrument_id,
        "timeframe": timeframe, "candles": manifest_rows,
    }
    actual_hash = hashlib.sha256(json.dumps(
        payload, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()).hexdigest()
    if actual_hash != dataset_hash:
        raise StructuralHypothesisError("dataset_hash_manifest_mismatch")
    return tuple(record_ids)


def generate_structural_hypotheses(
    candles: Iterable[Candle],
    *,
    instrument_id: str,
    timeframe: str,
    dataset_id: str,
    dataset_hash: str,
    source_ids: tuple[str, ...],
    evidence_ids: tuple[str, ...],
    candle_evidence_manifest: tuple[dict, ...],
    as_of_index: int | None = None,
    pivot_left: int = 2,
    pivot_right: int = 2,
    lookback: int = 12,
) -> StructuralHypothesisReport:
    """Generate bounded OB hypotheses from confirmed swing breaks.

    Every candle must have an ordered manifest row containing its exact record ID,
    source ID, timestamp and OHLCV values. dataset_hash is recomputed over that
    manifest. This detects omissions, swaps and tampering within the supplied
    payload, but does not authenticate the manifest against a journal/provider.
    Callers must still obtain and verify it from an accepted GFIMAC snapshot.
    """
    instrument = _identity(instrument_id, "instrument_id")
    tf = _identity(timeframe, "timeframe")
    dataset = _identity(dataset_id, "dataset_id")
    digest = _identity(dataset_hash, "dataset_hash")
    if len(digest) != 64:
        raise StructuralHypothesisError("dataset_hash_must_be_sha256")
    try:
        int(digest, 16)
    except ValueError as exc:
        raise StructuralHypothesisError("dataset_hash_must_be_sha256") from exc
    sources = _unique_ids(source_ids, "source_ids")
    evidence = _unique_ids(evidence_ids, "evidence_ids")
    rows = validate_candles(candles)
    manifest_record_ids = _validate_candle_evidence_manifest(
        rows, candle_evidence_manifest, dataset_id=dataset,
        instrument_id=instrument, timeframe=tf, dataset_hash=digest,
        source_ids=sources, evidence_ids=evidence,
    )
    cutoff = len(rows) - 1 if as_of_index is None else as_of_index
    if isinstance(cutoff, bool) or not isinstance(cutoff, int) or cutoff < 4 or cutoff >= len(rows):
        raise StructuralHypothesisError("as_of_index_out_of_range")
    evidence_for_cutoff = manifest_record_ids[:cutoff + 1]
    try:
        structures = detect_order_blocks(
            rows, pivot_left=pivot_left, pivot_right=pivot_right,
            lookback=lookback, as_of_index=cutoff,
        )
    except MarketStructureError as exc:
        raise StructuralHypothesisError("market_structure_validation_failed") from exc

    by_direction = {
        "bullish": [row for row in structures if row["kind"] == "bullish"],
        "bearish": [row for row in structures if row["kind"] == "bearish"],
    }
    output = []
    for item in structures:
        direction = item["kind"]
        opposing = "bearish" if direction == "bullish" else "bullish"
        displacement = item["displacement_index"]
        origin = item["origin_index"]
        status = "INVALIDATED" if item["status"] == "invalidated" else "RESEARCH_CANDIDATE"
        structure_payload = {
            "dataset_id": dataset, "dataset_hash": digest,
            "instrument_id": instrument, "timeframe": tf,
            "direction": direction, "origin_index": origin,
            "displacement_index": displacement, "as_of_index": cutoff,
            "zone_low": item["zone_low"], "zone_high": item["zone_high"],
        }
        structure_ref = hashlib.sha256(json.dumps(
            structure_payload, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode()).hexdigest()
        opposing_refs = []
        for opposite in by_direction[opposing]:
            if opposite["displacement_index"] <= cutoff:
                opposing_payload = {
                    "direction": opposing,
                    "origin_index": opposite["origin_index"],
                    "displacement_index": opposite["displacement_index"],
                    "zone_low": opposite["zone_low"],
                    "zone_high": opposite["zone_high"],
                    "dataset_hash": digest,
                }
                opposing_refs.append(hashlib.sha256(json.dumps(
                    opposing_payload, sort_keys=True, separators=(",", ":"), allow_nan=False
                ).encode()).hexdigest())
        opposing_refs = tuple(sorted(set(opposing_refs)))
        candidate_id = hashlib.sha256(
            (structure_ref + "|" + "|".join(evidence_for_cutoff)).encode()
        ).hexdigest()
        output.append(StructuralHypothesis(
            hypothesis_id=candidate_id,
            instrument_id=instrument,
            timeframe=tf,
            side_bias="BUY" if direction == "bullish" else "SELL",
            status=status,
            as_of_utc=rows[cutoff].timestamp_utc,
            displacement_time_utc=rows[displacement].timestamp_utc,
            origin_time_utc=rows[origin].timestamp_utc,
            zone_low=float(item["zone_low"]),
            zone_high=float(item["zone_high"]),
            supporting_source_ids=sources,
            supporting_evidence_ids=evidence_for_cutoff,
            counter_structure_refs=opposing_refs,
            structure_ref=structure_ref,
            explanation=(
                "Confirmed swing close-break plus opposing-origin candle; "
                "structure only, not an entry trigger or trade recommendation."
            ),
        ))
    output.sort(key=lambda row: (row.as_of_utc, row.displacement_time_utc, row.side_bias, row.hypothesis_id))
    return StructuralHypothesisReport(
        instrument_id=instrument, timeframe=tf, dataset_id=dataset,
        dataset_hash=digest, as_of_index=cutoff,
        as_of_utc=rows[cutoff].timestamp_utc,
        hypotheses=tuple(output),
        rejected_structure_count=sum(1 for row in structures if row["status"] == "invalidated"),
        limitations=(
            "The content-addressed per-candle manifest proves internal payload consistency only; caller/GFIMAC authenticity is not independently verified here.",
            "Order-block heuristics are descriptive hypotheses, not validated predictive edges.",
            "No entry trigger, entry/stop/target levels, score, probability, position size or risk/prop approval is generated.",
            "OHLC candles cannot reveal tick-level path, order flow, executable liquidity or broker fills.",
            "Opposing structures are counter-evidence references; absence of one does not prove directional certainty.",
        ),
        human_review_required=True,
        execution_allowed=False,
    )
