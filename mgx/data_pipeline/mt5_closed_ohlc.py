"""Strict parser for the versioned MT5 closed-OHLC v2 export contract.

This is an ingestion boundary only: it does not fetch data, authenticate a
terminal, infer broker identity, or authorize trading.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import math
import re
from typing import Mapping, Sequence


_TIMEFRAMES = {"M5": 300, "M15": 900, "M30": 1800, "H1": 3600,
               "H4": 14400, "D1": 86400, "W1": 604800}
_REQUIRED = {
    "schema_version", "source", "broker_server_id", "terminal_instance_id",
    "symbol", "timeframe", "bar_open_utc", "server_utc_offset_seconds",
    "offset_evidence_ref", "offset_verified_at_utc", "offset_valid_from_utc",
    "offset_valid_until_utc", "open", "high", "low", "close", "tick_volume",
    "volume_kind", "bar_closed", "captured_at_utc",
}
_OPTIONAL = {"contract_version"}


def _utc(value: object, field: str) -> datetime:
    if not isinstance(value, str) or not value.endswith("Z"):
        raise ValueError(f"{field}_must_be_utc_z_timestamp")
    try:
        parsed = datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError as exc:
        raise ValueError(f"{field}_invalid_timestamp") from exc
    if parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise ValueError(f"{field}_must_be_utc")
    return parsed.astimezone(timezone.utc)


def _price(value: object, field: str) -> Decimal:
    if not isinstance(value, str):
        raise ValueError(f"{field}_must_be_decimal_string")
    try:
        number = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError(f"{field}_invalid_decimal") from exc
    if not number.is_finite() or number <= 0:
        raise ValueError(f"{field}_must_be_positive_finite")
    return number


def parse_mt5_closed_ohlc_v2(
    rows: Sequence[Mapping[str, object]], *, expected_symbol: str,
    expected_timeframe: str, as_of_utc: str,
) -> tuple[dict[str, object], ...]:
    """Validate a homogeneous v2 batch and return normalized closed bars.

    The caller must separately establish trust in the operator-asserted source
    labels and preserve the original rows for audit/provenance.
    """
    if not isinstance(rows, (list, tuple)) or not rows:
        raise ValueError("closed_ohlc_batch_empty_or_invalid")
    if not isinstance(expected_symbol, str) or not expected_symbol.strip():
        raise ValueError("expected_symbol_required")
    if expected_timeframe not in _TIMEFRAMES:
        raise ValueError("expected_timeframe_unsupported")
    as_of = _utc(as_of_utc, "as_of_utc")
    normalized = []
    batch_identity = None
    previous_open = None

    for index, row in enumerate(rows):
        if not isinstance(row, Mapping):
            raise ValueError(f"row_{index}_must_be_object")
        keys = set(row)
        if not _REQUIRED.issubset(keys) or keys - (_REQUIRED | _OPTIONAL):
            raise ValueError(f"row_{index}_schema_fields_invalid")
        if row.get("schema_version") != "2" or row.get("source") != "MT5_TERMINAL":
            raise ValueError(f"row_{index}_contract_version_unsupported")
        if row.get("volume_kind") != "BROKER_TICK" or row.get("bar_closed") != "true":
            raise ValueError(f"row_{index}_bar_not_explicitly_closed")
        if (row.get("symbol") != expected_symbol or row.get("timeframe") != expected_timeframe
                or not re.fullmatch(r"[A-Z0-9][A-Z0-9._-]{0,31}", str(row.get("symbol", "")))):
            raise ValueError(f"row_{index}_instrument_scope_mismatch")

        identity = tuple(row[name] for name in (
            "broker_server_id", "terminal_instance_id", "symbol", "timeframe",
            "server_utc_offset_seconds", "offset_evidence_ref",
            "offset_verified_at_utc", "offset_valid_from_utc", "offset_valid_until_utc",
        ))
        if any(not isinstance(value, str) or not value.strip() for value in identity):
            raise ValueError(f"row_{index}_provenance_missing")
        if batch_identity is None:
            batch_identity = identity
        elif identity != batch_identity:
            raise ValueError("closed_ohlc_batch_mixed_provenance")

        try:
            offset = int(str(row["server_utc_offset_seconds"]))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"row_{index}_server_offset_invalid") from exc
        if str(offset) != row["server_utc_offset_seconds"] or abs(offset) > 86400:
            raise ValueError(f"row_{index}_server_offset_invalid")

        opened = _utc(row["bar_open_utc"], f"row_{index}_bar_open_utc")
        captured = _utc(row["captured_at_utc"], f"row_{index}_captured_at_utc")
        verified = _utc(row["offset_verified_at_utc"], f"row_{index}_offset_verified_at_utc")
        valid_from = _utc(row["offset_valid_from_utc"], f"row_{index}_offset_valid_from_utc")
        valid_until = _utc(row["offset_valid_until_utc"], f"row_{index}_offset_valid_until_utc")
        if not valid_from <= verified < valid_until or not valid_from <= opened < valid_until:
            raise ValueError(f"row_{index}_offset_evidence_outside_validity_window")
        close_time = opened.timestamp() + _TIMEFRAMES[expected_timeframe]
        if captured.timestamp() < close_time or captured > as_of or verified > captured:
            raise ValueError(f"row_{index}_capture_time_invalid_for_closed_bar")
        if previous_open is not None and opened <= previous_open:
            raise ValueError("closed_ohlc_rows_not_strictly_chronological")
        previous_open = opened

        prices = {field: _price(row[field], f"row_{index}_{field}")
                  for field in ("open", "high", "low", "close")}
        if prices["high"] < max(prices.values()) or prices["low"] > min(prices.values()):
            raise ValueError(f"row_{index}_ohlc_relationship_invalid")
        volume = row["tick_volume"]
        if not isinstance(volume, str) or not volume.isdigit():
            raise ValueError(f"row_{index}_tick_volume_invalid")

        float_prices = {field: float(value) for field, value in prices.items()}
        if any(not math.isfinite(value) for value in float_prices.values()):
            raise ValueError(f"row_{index}_ohlc_float_conversion_overflow")
        normalized.append({
            "time": opened.timestamp(),
            **float_prices,
            "tick_volume": int(volume),
            "volume": int(volume),
            "symbol": expected_symbol,
            "timeframe": expected_timeframe,
            "source": "MT5_TERMINAL",
            "broker_server_id": row["broker_server_id"],
            "terminal_instance_id": row["terminal_instance_id"],
            "bar_closed": True,
            "captured_at_utc": captured.isoformat().replace("+00:00", "Z"),
        })
    return tuple(normalized)
