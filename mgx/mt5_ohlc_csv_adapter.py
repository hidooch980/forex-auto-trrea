"""Read-only normalizer for the MGX MT5 closed-OHLC CSV schema v2.

The caller supplies the file bytes and a reviewed GFIMAC source contract.
This module performs no file I/O, network access, source registration, health
promotion, scheduling, account access, or trading.
"""
from __future__ import annotations

import csv
from datetime import datetime, timezone
import hashlib
import io
import json
import math
import re

from mgx.gfimac import DataRecord, DataStatus, SourceContract, SourceStatus, _utc
from mgx.provider_adapter import ProviderBatch, ProviderRequest


class MT5OHLCAdapterError(ValueError):
    """The supplied MT5 OHLC export cannot be safely normalized."""


MT5_OHLC_V2_COLUMNS = (
    "schema_version", "source", "broker_server_id", "terminal_instance_id",
    "symbol", "timeframe", "bar_open_utc", "server_utc_offset_seconds",
    "offset_evidence_ref", "offset_verified_at_utc", "offset_valid_from_utc",
    "offset_valid_until_utc", "open", "high", "low", "close", "tick_volume",
    "volume_kind", "bar_closed", "captured_at_utc",
)
_ALLOWED_TIMEFRAMES = {"M5", "M15", "M30", "H1", "H4", "D1", "W1"}
_SAFE_LABEL = re.compile(r"[A-Za-z0-9._:/-]{1,128}")


def _label(value: str, field: str) -> str:
    if not isinstance(value, str) or _SAFE_LABEL.fullmatch(value) is None:
        raise MT5OHLCAdapterError(field + "_invalid")
    return value


def _utc_text(value: str, field: str) -> datetime:
    try:
        parsed = _utc(value, field)
    except (TypeError, ValueError) as exc:
        raise MT5OHLCAdapterError(field + "_must_be_utc") from exc
    return parsed


def _number(value: str, field: str, *, allow_zero: bool = False) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise MT5OHLCAdapterError(field + "_not_numeric") from exc
    if not math.isfinite(parsed) or (parsed < 0 if allow_zero else parsed <= 0):
        raise MT5OHLCAdapterError(field + "_outside_allowed_range")
    return parsed


def normalize_mt5_ohlc_csv_v2(
    csv_text: str,
    *,
    request: ProviderRequest,
    source: SourceContract,
    source_revision: int,
    received_at_utc: str,
    rights_basis: str,
    max_rows: int = 10000,
) -> ProviderBatch:
    """Normalize caller-supplied exporter CSV into a typed, review-gated batch.

    Identity labels and UTC-offset evidence are preserved as operator claims;
    they are not cryptographically authenticated. The source must already be
    REVIEWED in the caller's persistent registry before ingestion.
    """
    if not isinstance(csv_text, str) or not csv_text.strip():
        raise MT5OHLCAdapterError("csv_text_required")
    if not isinstance(request, ProviderRequest):
        raise MT5OHLCAdapterError("provider_request_required")
    if not isinstance(source, SourceContract):
        raise MT5OHLCAdapterError("source_contract_required")
    request.validate()
    source.validate()
    if source.status is not SourceStatus.REVIEWED:
        raise MT5OHLCAdapterError("mt5_source_must_be_reviewed")
    if request.category != "ohlc_candles":
        raise MT5OHLCAdapterError("request_category_must_be_ohlc_candles")
    if request.asset_class != "FX":
        raise MT5OHLCAdapterError("request_asset_class_must_be_FX")
    if request.symbol not in source.coverage or request.category not in source.data_categories:
        raise MT5OHLCAdapterError("source_contract_scope_mismatch")
    if isinstance(source_revision, bool) or not isinstance(source_revision, int) or source_revision < 1:
        raise MT5OHLCAdapterError("source_revision_must_be_positive_integer")
    _label(rights_basis, "rights_basis")
    if rights_basis.upper() in {"UNKNOWN", "UNVERIFIED"}:
        raise MT5OHLCAdapterError("rights_basis_unverified")
    received = _utc_text(received_at_utc, "received_at_utc")
    as_of = _utc_text(request.as_of_utc, "request_as_of_utc")
    if received > as_of:
        raise MT5OHLCAdapterError("batch_received_after_request_cutoff")
    if len(csv_text.encode("utf-8")) > 25_000_000:
        raise MT5OHLCAdapterError("csv_payload_too_large")

    reader = csv.DictReader(io.StringIO(csv_text, newline=""))
    if tuple(reader.fieldnames or ()) != MT5_OHLC_V2_COLUMNS:
        raise MT5OHLCAdapterError("mt5_ohlc_v2_header_mismatch")
    rows = list(reader)
    if not rows:
        raise MT5OHLCAdapterError("mt5_ohlc_rows_required")
    if len(rows) > max_rows or len(rows) > 10000:
        raise MT5OHLCAdapterError("mt5_ohlc_row_limit_exceeded")

    file_digest = hashlib.sha256(csv_text.encode("utf-8")).hexdigest()
    records = []
    seen = set()
    identities = set()
    for index, row in enumerate(rows):
        if None in row or any(value is None for value in row.values()):
            raise MT5OHLCAdapterError("mt5_ohlc_row_width_mismatch")
        if row["schema_version"] != "2" or row["source"] != "MT5_TERMINAL":
            raise MT5OHLCAdapterError("mt5_ohlc_schema_or_source_mismatch")
        broker = _label(row["broker_server_id"], "broker_server_id")
        terminal = _label(row["terminal_instance_id"], "terminal_instance_id")
        symbol = _label(row["symbol"], "symbol")
        timeframe = row["timeframe"]
        if timeframe not in _ALLOWED_TIMEFRAMES:
            raise MT5OHLCAdapterError("timeframe_not_supported")
        if symbol != request.symbol:
            raise MT5OHLCAdapterError("row_symbol_does_not_match_request")
        if request.market_scope != broker + "/" + terminal:
            raise MT5OHLCAdapterError("row_market_scope_does_not_match_request")
        if row["bar_closed"].lower() != "true":
            raise MT5OHLCAdapterError("only_closed_bars_are_accepted")
        if row["volume_kind"] != "BROKER_TICK":
            raise MT5OHLCAdapterError("unsupported_or_ambiguous_volume_kind")

        bar_time = _utc_text(row["bar_open_utc"], "bar_open_utc")
        captured = _utc_text(row["captured_at_utc"], "captured_at_utc")
        verified = _utc_text(row["offset_verified_at_utc"], "offset_verified_at_utc")
        valid_from = _utc_text(row["offset_valid_from_utc"], "offset_valid_from_utc")
        valid_until = _utc_text(row["offset_valid_until_utc"], "offset_valid_until_utc")
        offset_ref = row["offset_evidence_ref"]
        if not isinstance(offset_ref, str) or not offset_ref.strip() or len(offset_ref) > 512:
            raise MT5OHLCAdapterError("offset_evidence_reference_required")
        try:
            offset = int(row["server_utc_offset_seconds"])
        except (TypeError, ValueError) as exc:
            raise MT5OHLCAdapterError("server_utc_offset_invalid") from exc
        if not -50400 <= offset <= 50400 or valid_from >= valid_until:
            raise MT5OHLCAdapterError("server_utc_offset_evidence_invalid")
        if not (valid_from <= bar_time < valid_until) or verified > captured:
            raise MT5OHLCAdapterError("bar_outside_operator_offset_evidence_window")
        if captured > received or captured > as_of:
            raise MT5OHLCAdapterError("bar_capture_after_batch_or_request_cutoff")

        opening = _number(row["open"], "open")
        high = _number(row["high"], "high")
        low = _number(row["low"], "low")
        close = _number(row["close"], "close")
        volume = _number(row["tick_volume"], "tick_volume", allow_zero=True)
        if high < max(opening, close, low) or low > min(opening, close, high):
            raise MT5OHLCAdapterError("ohlc_price_geometry_invalid")

        identity = (symbol, timeframe, bar_time.isoformat())
        if identity in identities:
            raise MT5OHLCAdapterError("duplicate_symbol_timeframe_bar")
        identities.add(identity)
        value = {
            "schema_version": "2", "timeframe": timeframe,
            "bar_open_utc": row["bar_open_utc"], "open": opening,
            "high": high, "low": low, "close": close,
            "volume": volume, "volume_kind": "BROKER_TICK",
            "bar_closed": True, "broker_server_id": broker,
            "terminal_instance_id": terminal,
            "server_utc_offset_seconds": offset,
            "offset_evidence_ref": offset_ref,
            "offset_verified_at_utc": row["offset_verified_at_utc"],
            "offset_valid_from_utc": row["offset_valid_from_utc"],
            "offset_valid_until_utc": row["offset_valid_until_utc"],
            "captured_at_utc": row["captured_at_utc"],
            "identity_authentication": "OPERATOR_ASSERTED_NOT_CRYPTOGRAPHIC",
        }
        canonical = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
        record_id = "mt5ohlc:" + hashlib.sha256(
            (file_digest + ":" + str(index) + ":" + canonical).encode("utf-8")
        ).hexdigest()
        if record_id in seen:
            raise MT5OHLCAdapterError("duplicate_record_id")
        seen.add(record_id)
        records.append(DataRecord(
            record_id=record_id, source_id=source.source_id,
            source_version="mt5-ohlc-exporter-schema-v2",
            symbol=symbol, asset_class="FX", category="ohlc_candles",
            event_time_utc=row["bar_open_utc"],
            receive_time_utc=row["captured_at_utc"],
            processing_time_utc=received_at_utc,
            timezone_name="UTC", value=value, unit="OHLC_PRICE_AND_BROKER_TICK_VOLUME",
            quality_status=DataStatus.VALID,
            confidence_metadata={
                "ingestion": "LOCAL_MT5_CSV_V2",
                "file_sha256": file_digest,
                "row_index": index,
                "offset_evidence_is_operator_asserted": True,
            },
            version="1", market_scope=request.market_scope,
            rights_basis=rights_basis,
        ))

    return ProviderBatch(
        request_id=request.request_id, source_id=source.source_id,
        source_revision=source_revision, adapter_id="mgx.mt5_ohlc_csv",
        adapter_version="1.0.0", source_version="mt5-ohlc-exporter-schema-v2",
        rights_basis=rights_basis, received_at_utc=received_at_utc,
        complete=True, records=tuple(records),
    )
