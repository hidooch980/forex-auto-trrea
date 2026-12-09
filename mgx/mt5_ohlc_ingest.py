""""Strict importer for versioned, operator-identified MT5 closed OHLC exports.

Schema v2 requires broker-server and terminal-instance labels plus explicit
UTC-offset evidence and validity bounds. These are operator assertions, not
cryptographic proof of broker identity. Schema v1 is quarantined: it is never
silently upgraded or mixed with v2. No network, account identifiers or orders.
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
TIMEFRAME_SECONDS = {"M5": 300, "M15": 900, "M30": 1800, "H1": 3600, "H4": 14400, "D1": 86400, "W1": 604800}
TIMEFRAME_SECONDS = {"M5": 300, "M15": 900, "M30": 1800, "H1": 3600, "H4": 14400, "D1": 86400, "W1": 604800}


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
    """Load v2 bars grouped by (broker_server_id, terminal_instance_id, symbol, timeframe).

    Exact duplicate rows are idempotent. Conflicting duplicate bars fail closed.
    V1 files raise a dedicated legacy-quarantine error and must be reviewed
    outside broker-specific validation; identity is never inferred.
    """
    grouped: dict[tuple[str, str, str, str], dict[str, tuple[dict[str, Any], tuple[Any, ...]]]] = defaultdict(dict)
    with Path(path).open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        header = tuple(reader.fieldnames or ())
        if header == LEGACY_V1_FIELDS:
            raise ValueError("ohlc_schema_v1_legacy_unverified_quarantined")
        if header != EXPECTED_FIELDS:
            raise ValueError("ohlc_csv_header_must_match_exact_v2_schema")
        for line, row in enumerate(reader, start=2):
            if None in row or any(v is None for v in row.values()):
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
            if not evidence or len(evidence) > 512:
                raise ValueError(f"line_{line}_offset_evidence_ref_required")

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
            if not valid_from <= stamp <= valid_until:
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
    return {
        key: [bars[t][0] for t in sorted(bars)]
        for key, bars in sorted(grouped.items())
    }


def build_reports_from_closed_ohlc_csv(
    path: str | Path, *, as_of_utc: str, max_candle_age_seconds: int = 7200,
) -> list[dict[str, Any]]:
    """Build research-only reports, isolated by asserted broker and terminal identity."""
    groups = load_closed_ohlc_csv(path)
    reports = []
    now = _utc(as_of_utc, "as_of_utc")
    for (broker, terminal, symbol, timeframe), candles in groups.items():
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
        elif gaps:
            quality = "GAP"
        elif age > max_candle_age_seconds:
            quality = "STALE"
        else:
            quality = "VALID"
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
        report["quality_audit"] = {
            "status": quality, "gap_count": len(gaps), "gap_candidates": gaps,
            "gap_semantics": "Calendar/session closures are not inferred; each interval is a candidate requiring session/holiday review.",
        }
        if quality != "VALID":
            report["analysis_state"] = {
                "FUTURE": "WAIT_FUTURE_OHLC",
                "GAP": "WAIT_GAP_REVIEW",
                "STALE": "WAIT_STALE_OHLC",
            }[quality]
        report["trade_signal"] = "NO_TRADE"
        report["execution_allowed"] = False
        reports.append(report)
    return reports


def audit_closed_ohlc_csv(
    path: str | Path, *, as_of_utc: str, max_candle_age_seconds: int = 7200,
) -> dict[str, Any]:
    """Return a fail-closed quality summary; no gaps are auto-filled or silently ignored."""
    try:
        reports = build_reports_from_closed_ohlc_csv(
            path, as_of_utc=as_of_utc,
            max_candle_age_seconds=max_candle_age_seconds,
        )
    except ValueError as exc:
        reason = str(exc)
        if "conflicting_duplicate" in reason:
            status = "CONFLICTED"
        elif "future" in reason or "after_capture" in reason:
            status = "FUTURE"
        else:
            status = "INVALID"
        return {
            "status": status, "group_count": 0, "valid_groups": 0,
            "stale_groups": 0, "gap_groups": 0,
            "future_groups": 1 if status == "FUTURE" else 0,
            "conflicted_groups": 1 if status == "CONFLICTED" else 0,
            "invalid_groups": 1 if status == "INVALID" else 0,
            "errors": [reason], "groups": [], "auto_filled_gaps": 0,
        }
    groups = [{
        "broker_server_id": r["broker_server_id"],
        "terminal_instance_id": r["terminal_instance_id"],
        "symbol": r["symbol"], "timeframe": r["timeframe"],
        "status": r["data_quality"], "candle_count": r["candle_count"],
        "gap_count": r["quality_audit"]["gap_count"],
        "last_closed_candle_utc": r["last_closed_candle_utc"],
        "last_candle_age_seconds": r["last_candle_age_seconds"],
    } for r in reports]
    counts = {name.lower() + "_groups": sum(g["status"] == name for g in groups)
              for name in ("VALID", "STALE", "GAP", "FUTURE", "CONFLICTED")}
    statuses = {g["status"] for g in groups}
    overall = next((s for s in ("CONFLICTED", "FUTURE", "GAP", "STALE")
                    if s in statuses), "VALID")
    return {
        "status": overall, "group_count": len(groups), **counts,
        "invalid_groups": 0, "errors": [], "groups": groups,
        "auto_filled_gaps": 0,
        "gap_policy": "No interpolation, forward-fill, synthetic candle or automatic repair.",
        "coverage_limitations": "Leading/trailing missing history cannot be inferred without an operator-declared expected coverage interval; gap candidates cover only intervals between supplied bars.",
        "identity_status": "OPERATOR_ASSERTED_UNVERIFIED",
        "trade_signal": "NO_TRADE", "execution_allowed": False,
    }


def audit_closed_ohlc_csv(
    path: str | Path, *, as_of_utc: str, max_candle_age_seconds: int = 7200,
) -> dict[str, Any]:
    """Return a fail-closed quality summary; no gaps are auto-filled."""
    try:
        reports = build_reports_from_closed_ohlc_csv(
            path, as_of_utc=as_of_utc,
            max_candle_age_seconds=max_candle_age_seconds,
        )
    except ValueError as exc:
        reason = str(exc)
        if "conflicting_duplicate" in reason:
            status = "CONFLICTED"
        elif "future" in reason:
            status = "FUTURE"
        else:
            status = "INVALID"
        return {
            "status": status, "group_count": 0, "valid_groups": 0,
            "stale_groups": 0, "gap_candidate_groups": 0,
            "future_groups": 1 if status == "FUTURE" else 0,
            "conflicted_groups": 1 if status == "CONFLICTED" else 0,
            "invalid_groups": 1 if status == "INVALID" else 0,
            "errors": [reason], "groups": [], "auto_filled_gaps": 0,
        }
    groups = [{
        "broker_server_id": r["broker_server_id"],
        "terminal_instance_id": r["terminal_instance_id"],
        "symbol": r["symbol"], "timeframe": r["timeframe"],
        "status": r["data_quality"], "candle_count": r["candle_count"],
        "gap_count": r["quality_audit"]["gap_count"],
        "last_closed_candle_utc": r["last_closed_candle_utc"],
        "last_candle_age_seconds": r["last_candle_age_seconds"],
    } for r in reports]
    counts = {
        "valid_groups": sum(g["status"] == "VALID" for g in groups),
        "stale_groups": sum(g["status"] == "STALE" for g in groups),
        "gap_candidate_groups": sum(g["status"] == "GAP_CANDIDATE" for g in groups),
        "future_groups": sum(g["status"] == "FUTURE" for g in groups),
        "conflicted_groups": sum(g["status"] == "CONFLICTED" for g in groups),
    }
    statuses = {g["status"] for g in groups}
    overall = next((s for s in ("CONFLICTED", "FUTURE", "GAP_CANDIDATE", "STALE")
                    if s in statuses), "VALID")
    return {
        "status": overall, "group_count": len(groups), **counts,
        "invalid_groups": 0, "errors": [], "groups": groups,
        "auto_filled_gaps": 0,
        "gap_policy": "No interpolation, forward-fill, synthetic candle or automatic repair.",
        "identity_status": "OPERATOR_ASSERTED_UNVERIFIED",
        "trade_signal": "NO_TRADE", "execution_allowed": False,
    }
