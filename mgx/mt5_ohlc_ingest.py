"""Strict importer and quality auditor for operator-identified MT5 closed OHLC exports.

Schema v2 requires broker/terminal labels and explicit UTC-offset evidence.
Those labels remain operator assertions, not cryptographic identity proof.
Schema v1 is quarantined; no network, account identifiers or orders.
"""
from __future__ import annotations

import csv
from collections import defaultdict
from datetime import datetime, timezone
import math
import re
from pathlib import Path
from typing import Any

from mgx.live_technical_reports import build_live_technical_report

EXPECTED_FIELDS = (
    "schema_version", "source", "broker_server_id", "terminal_instance_id",
    "symbol", "timeframe", "bar_open_utc", "server_utc_offset_seconds",
    "offset_evidence_ref", "offset_verified_at_utc", "offset_valid_from_utc",
    "offset_valid_until_utc", "open", "high", "low", "close", "tick_volume",
    "volume_kind", "bar_closed", "captured_at_utc",
)
LEGACY_V1_FIELDS = (
    "schema_version", "source", "symbol", "timeframe", "bar_open_utc",
    "server_utc_offset_seconds", "open", "high", "low", "close",
    "tick_volume", "volume_kind", "bar_closed", "captured_at_utc",
)
TIMEFRAMES = {"M5", "M15", "M30", "H1", "H4", "D1", "W1"}
TIMEFRAME_SECONDS = {
    "M5": 300, "M15": 900, "M30": 1800, "H1": 3600,
    "H4": 14400, "D1": 86400, "W1": 604800,
}


def _utc(value: str, field: str) -> datetime:
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, ValueError) as exc:
        raise ValueError(f"{field}_invalid") from exc
    if dt.tzinfo is None or dt.utcoffset() != timezone.utc.utcoffset(dt):
        raise ValueError(f"{field}_must_be_utc") from None
    return dt.astimezone(timezone.utc)


def _price(row: dict[str, str], field: str, line: int) -> float:
    try:
        value = float(row[field])
    except (TypeError, ValueError) as exc:
        raise ValueError(f"line_{line}_{field}_not_numeric") from exc
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"line_{line}_{field}_invalid")
    return value


def load_closed_ohlc_csv(
    path: str | Path,
) -> dict[tuple[str, str, str, str], list[dict[str, Any]]]:
    """Load v2 bars grouped by broker, terminal, symbol and timeframe.

    Exact duplicate rows are idempotent. Conflicting duplicate bars fail closed.
    V1 files raise a dedicated quarantine error; identity is never inferred.
    """
    grouped: dict[
        tuple[str, str, str, str],
        dict[str, tuple[dict[str, Any], tuple[Any, ...]]],
    ] = defaultdict(dict)
    with Path(path).open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        header = tuple(reader.fieldnames or ())
        if header == LEGACY_V1_FIELDS:
            raise ValueError("ohlc_schema_v1_legacy_unverified_quarantined")
        if header != EXPECTED_FIELDS:
            raise ValueError("ohlc_csv_header_must_match_exact_v2_schema")
        for line, row in enumerate(reader, start=2):
            if None in row or any(value is None for value in row.values()):
                raise ValueError(f"line_{line}_row_shape_invalid")
            if row["schema_version"] != "2" or row["source"] != "MT5_TERMINAL":
                raise ValueError(f"line_{line}_source_or_schema_invalid")
            if row["bar_closed"].strip().lower() != "true":
                raise ValueError(f"line_{line}_bar_not_explicitly_closed")

            broker = row["broker_server_id"].strip()
            terminal = row["terminal_instance_id"].strip()
            evidence = row["offset_evidence_ref"].strip()
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{1,95}", broker):
                raise ValueError(f"line_{line}_broker_server_id_invalid")
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{7,95}", terminal):
                raise ValueError(f"line_{line}_terminal_instance_id_invalid")
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,511}", evidence):
                raise ValueError(f"line_{line}_offset_evidence_ref_invalid")

            symbol = row["symbol"].strip().upper()
            timeframe = row["timeframe"].strip().upper()
            if not re.fullmatch(r"[A-Z0-9][A-Z0-9._-]{0,31}", symbol):
                raise ValueError(f"line_{line}_symbol_invalid")
            if timeframe not in TIMEFRAMES:
                raise ValueError(f"line_{line}_timeframe_invalid")
            try:
                offset = int(row["server_utc_offset_seconds"])
                tick_volume = int(row["tick_volume"])
            except (TypeError, ValueError) as exc:
                raise ValueError(f"line_{line}_integer_field_invalid") from exc
            if not -50400 <= offset <= 50400:
                raise ValueError(f"line_{line}_server_offset_invalid")
            if tick_volume < 0:
                raise ValueError(f"line_{line}_tick_volume_invalid")
            if row["volume_kind"] != "BROKER_TICK":
                raise ValueError(f"line_{line}_volume_semantics_invalid")

            stamp = _utc(row["bar_open_utc"], f"line_{line}_bar_open_utc")
            captured = _utc(row["captured_at_utc"], f"line_{line}_captured_at_utc")
            verified = _utc(row["offset_verified_at_utc"], f"line_{line}_offset_verified_at_utc")
            valid_from = _utc(row["offset_valid_from_utc"], f"line_{line}_offset_valid_from_utc")
            valid_until = _utc(row["offset_valid_until_utc"], f"line_{line}_offset_valid_until_utc")
            if valid_from >= valid_until:
                raise ValueError(f"line_{line}_offset_validity_range_invalid")
            if not valid_from <= stamp < valid_until:
                raise ValueError(f"line_{line}_bar_outside_offset_validity")
            if verified > captured:
                raise ValueError(f"line_{line}_offset_verification_after_capture")
            if stamp > captured:
                raise ValueError(f"line_{line}_bar_timestamp_after_capture")

            candle = {
                "timestamp_utc": stamp.isoformat().replace("+00:00", "Z"),
                "open": _price(row, "open", line),
                "high": _price(row, "high", line),
                "low": _price(row, "low", line),
                "close": _price(row, "close", line),
                "volume": tick_volume,
                "volume_kind": "BROKER_TICK",
            }
            provenance = (
                offset, evidence, verified.isoformat().replace("+00:00", "Z"),
                valid_from.isoformat().replace("+00:00", "Z"),
                valid_until.isoformat().replace("+00:00", "Z"),
            )
            if candle["high"] < max(candle["open"], candle["close"], candle["low"]):
                raise ValueError(f"line_{line}_ohlc_high_invalid")
            if candle["low"] > min(candle["open"], candle["close"], candle["high"]):
                raise ValueError(f"line_{line}_ohlc_low_invalid")
            key = (broker, terminal, symbol, timeframe)
            identity = candle["timestamp_utc"]
            prior = grouped[key].get(identity)
            if prior is not None and prior != (candle, provenance):
                raise ValueError(f"line_{line}_conflicting_duplicate_bar")
            grouped[key][identity] = (candle, provenance)

    if not grouped:
        raise ValueError("ohlc_csv_contains_no_candles")

    # A broker/terminal has one authoritative offset timeline across every
    # symbol and timeframe. Validity intervals are half-open: [from, until).
    # Adjacent DST windows may meet at one instant without overlapping.
    offset_windows: dict[tuple[str, str], set[tuple[Any, ...]]] = defaultdict(set)
    for (broker, terminal, _symbol, _timeframe), bars in grouped.items():
        for _, provenance in bars.values():
            offset_windows[(broker, terminal)].add(provenance)

    for identity, configurations in offset_windows.items():
        intervals = sorted(
            (
                _utc(config[3], "offset_valid_from_utc"),
                _utc(config[4], "offset_valid_until_utc"),
                config[0],
            )
            for config in configurations
        )
        for index, (start, end, offset) in enumerate(intervals):
            for other_start, other_end, other_offset in intervals[index + 1:]:
                if other_start >= end:
                    break
                if offset != other_offset and max(start, other_start) < min(end, other_end):
                    raise ValueError(
                        "ohlc_offset_validity_overlap_conflict:"
                        + ":".join(identity)
                    )

    return {
        key: [bars[timestamp][0] for timestamp in sorted(bars)]
        for key, bars in sorted(grouped.items())
    }


def _audit_group_bars(
    candles: list[dict[str, Any]], *, timeframe: str, now: datetime,
    max_candle_age_seconds: int,
) -> dict[str, Any]:
    if isinstance(max_candle_age_seconds, bool) or not isinstance(max_candle_age_seconds, int) or not 1 <= max_candle_age_seconds <= 604800:
        raise ValueError("max_candle_age_seconds_out_of_range")
    timestamps = [_utc(candle["timestamp_utc"], "bar_open_utc") for candle in candles]
    gaps = []
    expected = TIMEFRAME_SECONDS[timeframe]
    for prior, current in zip(timestamps, timestamps[1:]):
        delta = (current - prior).total_seconds()
        if delta > expected:
            gaps.append({
                "from_bar_utc": prior.isoformat().replace("+00:00", "Z"),
                "to_bar_utc": current.isoformat().replace("+00:00", "Z"),
                "elapsed_seconds": int(delta),
                "missing_interval_estimate": max(0, int(delta // expected) - 1),
                "classification": "UNEXPLAINED_INTERVAL_GAP_CANDIDATE",
            })
    last_time = timestamps[-1]
    age = (now - last_time).total_seconds()
    if age < 0:
        quality = "FUTURE"
    elif age > max_candle_age_seconds:
        quality = "STALE"
    elif gaps:
        quality = "GAP_CANDIDATE"
    else:
        quality = "VALID"
    return {
        "status": quality,
        "gap_count": len(gaps),
        "gap_candidates": gaps,
        "last_closed_candle_utc": last_time.isoformat().replace("+00:00", "Z"),
        "last_candle_age_seconds": round(age, 3),
        "coverage_limitations": (
            "Leading/trailing missing coverage cannot be inferred without an "
            "operator-declared expected coverage interval."
        ),
    }


def build_reports_from_closed_ohlc_csv(
    path: str | Path, *, as_of_utc: str, max_candle_age_seconds: int = 7200,
) -> list[dict[str, Any]]:
    """Build research-only reports, isolated by asserted broker and terminal identity."""
    groups = load_closed_ohlc_csv(path)
    now = _utc(as_of_utc, "as_of_utc")
    reports = []
    for (broker, terminal, symbol, timeframe), candles in groups.items():
        quality_audit = _audit_group_bars(
            candles, timeframe=timeframe, now=now,
            max_candle_age_seconds=max_candle_age_seconds,
        )
        quality = quality_audit["status"]
        if quality == "FUTURE":
            raise ValueError("ohlc_last_closed_bar_is_in_future")
        report = build_live_technical_report(
            symbol=symbol, timeframe=timeframe, candles=candles,
            as_of_utc=as_of_utc,
            max_candle_age_seconds=max_candle_age_seconds,
            closed_candles_only=True,
        )
        report["broker_server_id"] = broker
        report["terminal_instance_id"] = terminal
        report["identity_status"] = "OPERATOR_ASSERTED_UNVERIFIED"
        report["data_quality"] = quality
        report["quality_audit"] = quality_audit
        if quality != "VALID":
            report["analysis_state"] = {
                "STALE": "WAIT_STALE_OHLC",
                "GAP_CANDIDATE": "WAIT_GAP_REVIEW",
            }[quality]
        report["trade_signal"] = "NO_TRADE"
        report["execution_allowed"] = False
        reports.append(report)
    return reports


def audit_closed_ohlc_csv(
    path: str | Path, *, as_of_utc: str, max_candle_age_seconds: int = 7200,
) -> dict[str, Any]:
    """Summarize input quality without running indicators; never synthesize candles."""
    try:
        groups = load_closed_ohlc_csv(path)
        now = _utc(as_of_utc, "as_of_utc")
        audited = []
        for (broker, terminal, symbol, timeframe), candles in groups.items():
            quality = _audit_group_bars(
                candles, timeframe=timeframe, now=now,
                max_candle_age_seconds=max_candle_age_seconds,
            )
            audited.append({
                "broker_server_id": broker,
                "terminal_instance_id": terminal,
                "symbol": symbol,
                "timeframe": timeframe,
                "candle_count": len(candles),
                **quality,
            })
    except ValueError as exc:
        reason = str(exc)
        if "conflicting_duplicate" in reason:
            status = "CONFLICTED"
        elif "future" in reason:
            status = "FUTURE"
        else:
            status = "INVALID"
        return {
            "status": status,
            "group_count": 0,
            "valid_groups": 0,
            "stale_groups": 0,
            "gap_candidate_groups": 0,
            "future_groups": 1 if status == "FUTURE" else 0,
            "conflicted_groups": 1 if status == "CONFLICTED" else 0,
            "invalid_groups": 1 if status == "INVALID" else 0,
            "errors": [reason],
            "groups": [],
            "auto_filled_gaps": 0,
            "trade_signal": "NO_TRADE",
            "execution_allowed": False,
        }

    counts = {
        "valid_groups": sum(group["status"] == "VALID" for group in audited),
        "stale_groups": sum(group["status"] == "STALE" for group in audited),
        "gap_candidate_groups": sum(group["status"] == "GAP_CANDIDATE" for group in audited),
        "future_groups": sum(group["status"] == "FUTURE" for group in audited),
        "conflicted_groups": sum(group["status"] == "CONFLICTED" for group in audited),
    }
    statuses = {group["status"] for group in audited}
    overall = next(
        (status for status in ("CONFLICTED", "FUTURE", "STALE", "GAP_CANDIDATE")
         if status in statuses),
        "VALID",
    )
    return {
        "status": overall,
        "group_count": len(audited),
        **counts,
        "invalid_groups": 0,
        "errors": [],
        "groups": audited,
        "auto_filled_gaps": 0,
        "gap_policy": "No interpolation, forward-fill, synthetic candle or automatic repair.",
        "identity_status": "OPERATOR_ASSERTED_UNVERIFIED",
        "trade_signal": "NO_TRADE",
        "execution_allowed": False,
    }
