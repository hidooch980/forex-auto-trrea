"""Validated local MT5 CSV ingestion into the Phase 3 research journal.

This module is a local importer, not a market-data connection or daemon.
It never requests prices, accesses trading functions, or executes orders.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any

from mgx.phase3_runtime import Phase3Journal, Phase3StoreError


@dataclass(frozen=True)
class IngestResult:
    rows_seen: int
    quotes_accepted: int
    rows_rejected: int
    next_line: int
    rejection_reasons: tuple[str, ...]


def _utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise ValueError("received_utc_must_be_timezone_aware_utc")
    return parsed.astimezone(timezone.utc)


def _number(value: str, field: str, *, allow_zero: bool = True) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field}_not_numeric") from exc
    if not math.isfinite(number) or (number < 0 if allow_zero else number <= 0):
        raise ValueError(f"{field}_outside_valid_range")
    return number


def _identity_hash(row: dict[str, str]) -> str:
    canonical = json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def ingest_mt5_csv(
    csv_path: str | Path,
    journal: Phase3Journal,
    *,
    actor_ref: str = "mt5-local-collector",
    after_line: int = 0,
    max_rows: int = 10000,
) -> IngestResult:
    """Ingest at most max_rows after the CSV header; safe to replay idempotently.

    after_line counts data rows already considered (header is excluded). The
    caller should persist next_line as a local checkpoint. Replaying a range
    cannot duplicate journal events because each source row has a stable key.
    """
    if not isinstance(after_line, int) or isinstance(after_line, bool) or after_line < 0:
        raise ValueError("after_line_must_be_nonnegative_integer")
    if not isinstance(max_rows, int) or isinstance(max_rows, bool) or not 1 <= max_rows <= 10000:
        raise ValueError("max_rows_must_be_between_1_and_10000")
    path = Path(csv_path)
    required = {
        "schema_version", "source", "symbol", "calc_mode",
        "source_time_msc", "server_utc_offset_seconds", "received_utc", "bid", "ask", "last", "volume",
        "volume_real", "flags", "digits", "point", "tick_size", "quality",
        "capture_mode",
    }
    seen = accepted = rejected = 0
    reasons: list[str] = []
    next_line = after_line
    data_index = 0

    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if not reader.fieldnames or not required.issubset(set(reader.fieldnames)):
            raise ValueError("mt5_csv_header_missing_required_fields")
        # Reject duplicate or unknown columns before reading any values. This
        # prevents injected account/identity fields from entering quarantine
        # records and avoids ambiguous DictReader key overwrites.
        allowed = required | {"broker_server"}
        if len(reader.fieldnames) != len(set(reader.fieldnames)):
            raise ValueError("mt5_csv_header_duplicate_fields")
        if not set(reader.fieldnames).issubset(allowed):
            raise ValueError("mt5_csv_header_contains_unsupported_fields")
        for row in reader:
            if data_index < after_line:
                data_index += 1
                continue
            if seen >= max_rows:
                break
            seen += 1
            data_index += 1
            next_line = data_index
            extra_values = row.get(None, [])
            missing_values = any(value is None for key, value in row.items() if key is not None)
            clean = {str(k): ("" if v is None else str(v)) for k, v in row.items() if k is not None}
            identity_row = dict(clean)
            if extra_values:
                identity_row["__extra_values_sha256__"] = hashlib.sha256(
                    json.dumps(extra_values, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
                ).hexdigest()
            if missing_values:
                identity_row["__missing_values__"] = "1"
            row_hash = _identity_hash(identity_row)
            reason = None
            try:
                if extra_values or missing_values:
                    raise ValueError("mt5_csv_row_shape_invalid")
                received = _utc(clean.get("received_utc", ""))
                source_msc = int(clean.get("source_time_msc", ""))
                if source_msc <= 0:
                    raise ValueError("source_time_msc_invalid")
                server_offset = int(clean.get("server_utc_offset_seconds", ""))
                if not -50400 <= server_offset <= 50400:
                    raise ValueError("server_utc_offset_out_of_range")
                # MqlTick.time_msc is broker-server time, not UTC. Normalize
                # using the per-row offset captured by the MT5 collector.
                source_time = datetime.fromtimestamp(source_msc / 1000, tz=timezone.utc) - timedelta(seconds=server_offset)
                if source_time.timestamp() > received.timestamp() + 300:
                    raise ValueError("source_timestamp_too_far_in_future")
                if clean.get("schema_version") != "1":
                    raise ValueError("unsupported_mt5_csv_schema_version")
                if clean.get("source") != "MT5_TERMINAL":
                    raise ValueError("untrusted_mt5_csv_source_label")
                capture_mode = clean.get("capture_mode", "")
                if capture_mode not in {"ON_TICK", "POLL_LATEST"}:
                    raise ValueError("unsupported_mt5_capture_mode")
                symbol = clean.get("symbol", "").strip().upper()
                server = clean.get("broker_server", "").strip()
                if not re.fullmatch(r"[A-Z0-9][A-Z0-9._-]{0,31}", symbol):
                    raise ValueError("instrument_symbol_invalid")
                if (server and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 .:_-]{0,127}", server)):
                    raise ValueError("broker_server_identity_invalid")
                calc_mode = int(clean.get("calc_mode", ""))
                # The collector is explicitly FX-only. MQL5 calculation
                # modes 0 and 1 are FOREX and FOREX_NO_LEVERAGE.
                if calc_mode not in {0, 1}:
                    raise ValueError("calc_mode_not_forex")
                flags = int(clean.get("flags", ""))
                if not 0 <= flags <= 4294967295:
                    raise ValueError("tick_flags_out_of_range")
                bid = _number(clean.get("bid", ""), "bid", allow_zero=False)
                ask = _number(clean.get("ask", ""), "ask", allow_zero=False)
                if ask < bid:
                    raise ValueError("crossed_quote")
                if clean.get("quality") != "VALID":
                    raise ValueError("collector_quality_not_valid")
                last_raw = clean.get("last", "")
                last = None if last_raw == "" else _number(last_raw, "last")
                volume_raw = clean.get("volume", "")
                volume = None if volume_raw == "" else int(volume_raw)
                if volume is not None and volume < 0:
                    raise ValueError("volume_negative")
                volume_real_raw = clean.get("volume_real", "")
                volume_real = None if volume_real_raw == "" else _number(volume_real_raw, "volume_real")
                digits = int(clean.get("digits", ""))
                point = _number(clean.get("point", ""), "point", allow_zero=False)
                tick_size = _number(clean.get("tick_size", ""), "tick_size", allow_zero=False)
                if not 0 <= digits <= 12:
                    raise ValueError("digits_out_of_range")
            except (ValueError, OverflowError, OSError) as exc:
                reason = str(exc) or "invalid_quote_row"

            event_id = f"mt5-row-{row_hash[:32]}"
            idempotency_key = f"mt5-row:{row_hash}"
            if reason is None:
                payload: dict[str, Any] = {
                    "schema_version": clean["schema_version"],
                    "source": clean["source"],
                    "broker_server": server,
                    "symbol": symbol,
                    "calc_mode": calc_mode,
                    "source_time_msc": source_msc,
                    "source_time_server_utc_offset_seconds": server_offset,
                    "source_time_utc": source_time.isoformat().replace("+00:00", "Z"),
                    "received_utc": received.isoformat().replace("+00:00", "Z"),
                    "bid": bid,
                    "ask": ask,
                    "mid_derived": bid + (ask - bid) / 2.0,
                    "spread": ask - bid,
                    "last": last,
                    "tick_volume_source_value": volume,
                    "volume_real_source_value": volume_real,
                    "volume_semantics": "source_value_only_not_assumed_exchange_volume",
                    "flags": flags,
                    "digits": digits,
                    "point": point,
                    "tick_size": tick_size,
                    "capture_mode": capture_mode,
                    "quality": "VALID",
                    "raw_row_hash": row_hash,
                }
                event_type = "market_data_quote"
                subject = f"{server or 'MT5_TERMINAL'}:{symbol}"
                accepted += 1
            else:
                reasons.append(reason)
                payload = {
                    # Rejected source identity fields are untrusted and may
                    # contain control characters or spreadsheet formulas.
                    # Keep only a fixed reason and a digest of the row.
                    "reason": reason,
                    "raw_row_hash": row_hash,
                }
                event_type = "market_data_rejected"
                subject = "MT5_TERMINAL:REJECTED"

            # A row without a trustworthy UTC receive timestamp cannot be
            # journaled; retain the rejection in the returned report.
            try:
                recorded_at = _utc(clean.get("received_utc", "")).isoformat().replace("+00:00", "Z")
            except (ValueError, TypeError):
                rejected += 1
                reasons.append("received_utc_unusable_row_not_journaled")
                if reason is None:
                    accepted -= 1
                continue

            try:
                journal.append(
                    event_id=event_id,
                    event_type=event_type,
                    subject_id=subject,
                    actor_ref=actor_ref,
                    recorded_at_utc=recorded_at,
                    idempotency_key=idempotency_key,
                    payload=payload,
                )
            except Phase3StoreError:
                raise
            if reason is not None:
                rejected += 1

    return IngestResult(
        rows_seen=seen,
        quotes_accepted=accepted,
        rows_rejected=rejected,
        next_line=next_line,
        rejection_reasons=tuple(reasons),
    )
