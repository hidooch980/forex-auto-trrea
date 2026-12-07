"""Deterministic, research-only hypotheses from confirmed market structure.

Consumes caller-supplied historical candles with explicit persisted provenance.
It does not invent prices, entry plans, probabilities, risk approvals or orders.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import math
from typing import Iterable, Mapping

from mgx.gfimac import DataRecord
from mgx.persisted_evidence_intake import PersistedEvidenceSnapshot

from mgx.market_structure import Candle, MarketStructureError, detect_order_blocks, validate_candles


class StructuralHypothesisError(ValueError):
    """Invalid structural hypothesis request or provenance."""


@dataclass(frozen=True)
class StructuralHypothesis:
    hypothesis_id: str
    instrument_id: str
    asset_class: str | None
    market_scope: str | None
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
    asset_class: str | None
    market_scope: str | None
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
            or any(not isinstance(item, str) or not item.strip() for item in values)):
        raise StructuralHypothesisError(field + "_must_be_nonempty_unique_tuple")
    normalized = tuple(item.strip() for item in values)
    if len(normalized) != len(set(normalized)):
        raise StructuralHypothesisError(field + "_must_be_nonempty_unique_tuple")
    return tuple(sorted(normalized))


def _utc(value: str, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise StructuralHypothesisError(field + "_required")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise StructuralHypothesisError(field + "_invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise StructuralHypothesisError(field + "_must_be_utc")
    return parsed.astimezone(timezone.utc)


def _dataset_digest(dataset_id: str, instrument_id: str, timeframe: str,
                    manifest_rows: list[dict]) -> str:
    payload = {
        "dataset_id": dataset_id, "instrument_id": instrument_id,
        "timeframe": timeframe, "candles": manifest_rows,
    }
    return hashlib.sha256(json.dumps(
        payload, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()).hexdigest()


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
    actual_hash = _dataset_digest(dataset_id, instrument_id, timeframe, manifest_rows)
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
    asset_class: str | None = None,
    market_scope: str | None = None,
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
    asset = _identity(asset_class, "asset_class") if asset_class is not None else None
    scope = _identity(market_scope, "market_scope") if market_scope is not None else None
    if asset == "UNSPECIFIED" or scope == "UNSPECIFIED":
        raise StructuralHypothesisError("asset_class_and_market_scope_must_be_explicit")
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
    sources_for_cutoff = tuple(sorted({
        item["source_id"] for item in candle_evidence_manifest[:cutoff + 1]
    }))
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
            "instrument_id": instrument, "asset_class": asset,
            "market_scope": scope, "timeframe": tf,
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
        supporting_indices = tuple(sorted({
            origin, item["swing_index"], item["swing_confirmed_index"], displacement
        }))
        supporting_evidence = tuple(manifest_record_ids[index] for index in supporting_indices)
        supporting_sources = tuple(sorted({
            candle_evidence_manifest[index]["source_id"] for index in supporting_indices
        }))
        candidate_id = hashlib.sha256(
            (structure_ref + "|" + "|".join(supporting_evidence)).encode()
        ).hexdigest()
        output.append(StructuralHypothesis(
            hypothesis_id=candidate_id,
            instrument_id=instrument,
            asset_class=asset,
            market_scope=scope,
            timeframe=tf,
            side_bias="BUY" if direction == "bullish" else "SELL",
            status=status,
            as_of_utc=rows[cutoff].timestamp_utc,
            displacement_time_utc=rows[displacement].timestamp_utc,
            origin_time_utc=rows[origin].timestamp_utc,
            zone_low=float(item["zone_low"]),
            zone_high=float(item["zone_high"]),
            supporting_source_ids=supporting_sources,
            supporting_evidence_ids=supporting_evidence,
            counter_structure_refs=opposing_refs,
            structure_ref=structure_ref,
            explanation=(
                "Confirmed swing close-break plus opposing-origin candle; "
                "structure only, not an entry trigger or trade recommendation."
            ),
        ))
    output.sort(key=lambda row: (row.as_of_utc, row.displacement_time_utc, row.side_bias, row.hypothesis_id))
    return StructuralHypothesisReport(
        instrument_id=instrument, asset_class=asset, market_scope=scope,
        timeframe=tf, dataset_id=dataset,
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



def generate_structural_hypotheses_from_snapshot(
    snapshot: PersistedEvidenceSnapshot,
    *,
    pivot_left: int = 2,
    pivot_right: int = 2,
    lookback: int = 12,
) -> StructuralHypothesisReport:
    """Build structural hypotheses directly from one clean persisted GFIMAC snapshot.

    Unlike the lower-level manifest API, callers cannot provide candle rows or
    provenance labels independently: both are derived from the same snapshot.
    The snapshot remains a caller-provided object; this function validates its
    contract but does not independently authenticate the SQLite journal.
    """
    if not isinstance(snapshot, PersistedEvidenceSnapshot):
        raise StructuralHypothesisError("persisted_evidence_snapshot_required")
    if snapshot.disposition != "READY_FOR_ANALYST_ASSEMBLY":
        raise StructuralHypothesisError("persisted_evidence_snapshot_not_ready")
    if snapshot.execution_allowed or not snapshot.human_review_required:
        raise StructuralHypothesisError("snapshot_authority_invariant_failed")
    if snapshot.fusion is None or snapshot.fusion.status != "VALID":
        raise StructuralHypothesisError("clean_gfimac_fusion_required")
    if (snapshot.fusion.warning_record_ids or snapshot.fusion.rejected_record_ids
            or snapshot.fusion.conflicts):
        raise StructuralHypothesisError("gfimac_warnings_rejections_or_conflicts_present")
    for field, value in (
        ("symbol", snapshot.symbol), ("asset_class", snapshot.asset_class),
        ("market_scope", snapshot.market_scope),
    ):
        if not isinstance(value, str) or not value.strip() or value == "UNSPECIFIED":
            raise StructuralHypothesisError(field + "_must_be_explicit")
    if snapshot.requested_categories != ("ohlc_candles",):
        raise StructuralHypothesisError("snapshot_category_scope_mismatch")

    cutoff = _utc(snapshot.as_of_utc, "snapshot_as_of_utc")
    records = snapshot.records
    if not isinstance(records, tuple) or not records or any(
        not isinstance(record, DataRecord) for record in records
    ):
        raise StructuralHypothesisError("snapshot_persisted_data_records_required")
    record_ids = tuple(record.record_id for record in records)
    if (not isinstance(snapshot.record_ids, tuple)
            or any(not isinstance(item, str) or not item.strip() for item in snapshot.record_ids)
            or any(not isinstance(item, str) or not item.strip() for item in record_ids)
            or len(record_ids) != len(set(record_ids))
            or len(snapshot.record_ids) != len(set(snapshot.record_ids))
            or set(record_ids) != set(snapshot.record_ids)):
        raise StructuralHypothesisError("snapshot_record_manifest_mismatch")
    accepted_ids = snapshot.fusion.accepted_record_ids
    if (not isinstance(accepted_ids, tuple)
            or any(not isinstance(item, str) or not item.strip() for item in accepted_ids)
            or len(accepted_ids) != len(set(accepted_ids))
            or set(accepted_ids) != set(record_ids)):
        raise StructuralHypothesisError("all_snapshot_records_must_be_gfimac_accepted")

    if (not isinstance(snapshot.source_ids, tuple)
            or any(not isinstance(item, str) or not item.strip() for item in snapshot.source_ids)
            or len(snapshot.source_ids) != len(set(snapshot.source_ids))):
        raise StructuralHypothesisError("snapshot_source_manifest_invalid")
    if any(not isinstance(record.source_id, str) or not record.source_id.strip()
           for record in records):
        raise StructuralHypothesisError("snapshot_record_source_id_invalid")
    expected_sources = tuple(sorted({record.source_id.strip() for record in records}))
    if tuple(sorted(snapshot.source_ids)) != expected_sources:
        raise StructuralHypothesisError("snapshot_source_manifest_mismatch")
    if (not isinstance(snapshot.source_revisions, tuple)
            or any(not isinstance(item, tuple) or len(item) != 2
                   or not isinstance(item[0], str) or not item[0].strip()
                   for item in snapshot.source_revisions)
            or len({item[0] for item in snapshot.source_revisions}) != len(snapshot.source_revisions)):
        raise StructuralHypothesisError("snapshot_source_revisions_manifest_invalid")
    if (not isinstance(snapshot.source_health_states, tuple)
            or any(not isinstance(item, tuple) or len(item) != 2
                   or not isinstance(item[0], str) or not item[0].strip()
                   or not isinstance(item[1], str)
                   for item in snapshot.source_health_states)
            or len({item[0] for item in snapshot.source_health_states}) != len(snapshot.source_health_states)):
        raise StructuralHypothesisError("snapshot_source_health_manifest_invalid")
    revisions = dict(snapshot.source_revisions)
    health = dict(snapshot.source_health_states)
    if set(revisions) != set(expected_sources) or any(
        isinstance(revision, bool) or not isinstance(revision, int) or revision < 1
        for revision in revisions.values()
    ):
        raise StructuralHypothesisError("snapshot_source_revisions_incomplete")
    if set(health) != set(expected_sources) or any(
        state != "RECENT_SUCCESS_REPORTED" for state in health.values()
    ):
        raise StructuralHypothesisError("snapshot_source_health_not_recent")

    selected = []
    timeframes = set()
    for record in records:
        try:
            record.validate()
        except (TypeError, ValueError) as exc:
            raise StructuralHypothesisError("snapshot_data_record_invalid") from exc
        if _utc(record.receive_time_utc, "record_receive_time_utc") > cutoff:
            raise StructuralHypothesisError("record_received_after_snapshot_cutoff")
        if _utc(record.processing_time_utc, "record_processing_time_utc") > cutoff:
            raise StructuralHypothesisError("record_processed_after_snapshot_cutoff")
        if (record.symbol != snapshot.symbol or record.asset_class != snapshot.asset_class
                or record.market_scope != snapshot.market_scope
                or record.category != "ohlc_candles"):
            raise StructuralHypothesisError("snapshot_contains_nonmatching_ohlc_record")
        if _utc(record.event_time_utc, "record_event_time_utc") > cutoff:
            raise StructuralHypothesisError("future_ohlc_record_after_snapshot_cutoff")
        if not isinstance(record.confidence_metadata, Mapping):
            raise StructuralHypothesisError("ohlc_record_confidence_metadata_invalid")
        timeframe = record.confidence_metadata.get("timeframe")
        if not isinstance(timeframe, str) or not timeframe.strip():
            raise StructuralHypothesisError("ohlc_record_timeframe_required")
        if not isinstance(record.value, Mapping):
            raise StructuralHypothesisError("ohlc_record_value_must_be_mapping")
        required = ("open", "high", "low", "close")
        if any(key not in record.value for key in required):
            raise StructuralHypothesisError("ohlc_record_missing_price_field")
        volume = record.value.get("volume", 0.0)
        values = [record.value[key] for key in required] + [volume]
        if any(isinstance(value, bool) or not isinstance(value, (int, float))
               or not math.isfinite(float(value)) for value in values):
            raise StructuralHypothesisError("ohlc_record_values_must_be_finite_numbers")
        candle = Candle(
            timestamp_utc=record.event_time_utc,
            open=float(record.value["open"]), high=float(record.value["high"]),
            low=float(record.value["low"]), close=float(record.value["close"]),
            volume=float(volume),
        )
        selected.append((candle, record.record_id.strip(), record.source_id.strip()))
        timeframes.add(timeframe.strip())
    if len(timeframes) != 1:
        raise StructuralHypothesisError("one_timeframe_per_hypothesis_run_required")

    selected.sort(key=lambda item: _utc(item[0].timestamp_utc, "candle_timestamp_utc"))
    timestamps = [_utc(item[0].timestamp_utc, "candle_timestamp_utc") for item in selected]
    if len(timestamps) != len(set(timestamps)):
        raise StructuralHypothesisError("duplicate_ohlc_candle_timestamp")
    candles = tuple(item[0] for item in selected)
    manifest = tuple({
        "record_id": record_id, "source_id": source_id,
        "timestamp_utc": candle.timestamp_utc,
        "open": candle.open, "high": candle.high, "low": candle.low,
        "close": candle.close, "volume": candle.volume,
    } for candle, record_id, source_id in selected)
    sources = tuple(sorted({item[2] for item in selected}))
    evidence = tuple(item[1] for item in selected)
    timeframe = next(iter(timeframes))
    dataset_id = "|".join((
        "gfimac-snapshot", snapshot.symbol, snapshot.asset_class,
        snapshot.market_scope, timeframe,
        cutoff.isoformat().replace("+00:00", "Z"),
    ))
    manifest_rows = [{
        "record_id": item["record_id"], "source_id": item["source_id"],
        "timestamp_utc": item["timestamp_utc"],
        "open": float(item["open"]), "high": float(item["high"]),
        "low": float(item["low"]), "close": float(item["close"]),
        "volume": float(item["volume"]),
    } for item in manifest]
    digest = _dataset_digest(dataset_id, snapshot.symbol, timeframe, manifest_rows)
    return generate_structural_hypotheses(
        candles, instrument_id=snapshot.symbol, timeframe=timeframe,
        dataset_id=dataset_id, dataset_hash=digest, source_ids=sources,
        evidence_ids=evidence, candle_evidence_manifest=manifest,
        asset_class=snapshot.asset_class, market_scope=snapshot.market_scope,
        pivot_left=pivot_left, pivot_right=pivot_right, lookback=lookback,
    )
