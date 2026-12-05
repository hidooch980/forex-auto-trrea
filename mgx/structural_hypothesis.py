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


def generate_structural_hypotheses(
    candles: Iterable[Candle],
    *,
    instrument_id: str,
    timeframe: str,
    dataset_id: str,
    dataset_hash: str,
    source_ids: tuple[str, ...],
    evidence_ids: tuple[str, ...],
    as_of_index: int | None = None,
    pivot_left: int = 2,
    pivot_right: int = 2,
    lookback: int = 12,
) -> StructuralHypothesisReport:
    """Generate bounded OB hypotheses from confirmed swing breaks.

    All evidence IDs must identify the persisted dataset/candle evidence supplied
    by the caller. This function validates identifiers and dataset hash format,
    but cannot independently authenticate the journal or provider. Callers must
    build inputs from an accepted point-in-time GFIMAC snapshot.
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
    cutoff = len(rows) - 1 if as_of_index is None else as_of_index
    if isinstance(cutoff, bool) or not isinstance(cutoff, int) or cutoff < 4 or cutoff >= len(rows):
        raise StructuralHypothesisError("as_of_index_out_of_range")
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
            (structure_ref + "|" + "|".join(evidence)).encode()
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
            supporting_evidence_ids=evidence,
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
            "Requires caller-supplied persisted, accepted point-in-time candle evidence; provenance is not independently authenticated here.",
            "Order-block heuristics are descriptive hypotheses, not validated predictive edges.",
            "No entry trigger, entry/stop/target levels, score, probability, position size or risk/prop approval is generated.",
            "OHLC candles cannot reveal tick-level path, order flow, executable liquidity or broker fills.",
            "Opposing structures are counter-evidence references; absence of one does not prove directional certainty.",
        ),
        human_review_required=True,
        execution_allowed=False,
    )
