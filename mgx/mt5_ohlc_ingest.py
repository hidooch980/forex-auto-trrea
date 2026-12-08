"""Strict parser for the local MT5 closed-OHLC CSV exporter.

No network access, account data, broker APIs or order execution.
Rows are trusted as closed only when the exporter explicitly marks them true.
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
    "schema_version", "source", "symbol", "timeframe", "bar_open_utc",
    "server_utc_offset_seconds", "open", "high", "low", "close",
    "tick_volume", "volume_kind", "bar_closed", "captured_at_utc",
)
TIMEFRAMES = {"M5", "M15", "M30", "H1", "H4", "D1", "W1"}


def _utc(value: str, field: str) -> datetime:
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, ValueError) as exc:
        raise ValueError(f"{field}_invalid") from exc
    if dt.tzinfo is None or dt.utcoffset() != timezone.utc.utcoffset(dt):
        raise ValueError(f"{field}_must_be_utc")
    return dt.astimezone(timezone.utc)


def _price(row: dict[str, str], field: str, line: int) -> float:
    try:
        value = float(row[field])
    except (TypeError, ValueError) as exc:
        raise ValueError(f"line_{line}_{field}_not_numeric") from exc
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"line_{line}_{field}_invalid")
    return value


def load_closed_ohlc_csv(path: str | Path) -> dict[tuple[str, str], list[dict[str, Any]]]:
    """Load strict, deduplicated OHLC rows grouped by (symbol, timeframe).

    Exact duplicate rows are ignored (e.g. exporter restart); conflicting rows
    for the same instrument/timeframe/bar timestamp fail the entire import.
    """
    grouped: dict[tuple[str, str], dict[str, dict[str, Any]]] = defaultdict(dict)
    with Path(path).open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if tuple(reader.fieldnames or ()) != EXPECTED_FIELDS:
            raise ValueError("ohlc_csv_header_must_match_exact_schema")
        for line, row in enumerate(reader, start=2):
            if None in row or any(v is None for v in row.values()):
                raise ValueError(f"line_{line}_row_shape_invalid")
            if row["schema_version"] != "1" or row["source"] != "MT5_TERMINAL":
                raise ValueError(f"line_{line}_source_or_schema_invalid")
            if row["bar_closed"].strip().lower() != "true":
                raise ValueError(f"line_{line}_bar_not_explicitly_closed")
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
            if isinstance(offset, bool) or not -50400 <= offset <= 50400:
                raise ValueError(f"line_{line}_server_offset_invalid")
            if tick_volume < 0:
                raise ValueError(f"line_{line}_tick_volume_invalid")
            if row["volume_kind"] != "BROKER_TICK":
                raise ValueError(f"line_{line}_volume_semantics_invalid")
            stamp = _utc(row["bar_open_utc"], f"line_{line}_bar_open_utc")
            captured = _utc(row["captured_at_utc"], f"line_{line}_captured_at_utc")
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
            if candle["high"] < max(candle["open"], candle["close"], candle["low"]):
                raise ValueError(f"line_{line}_ohlc_high_invalid")
            if candle["low"] > min(candle["open"], candle["close"], candle["high"]):
                raise ValueError(f"line_{line}_ohlc_low_invalid")
            key = (symbol, timeframe)
            identity = candle["timestamp_utc"]
            prior = grouped[key].get(identity)
            if prior is not None and prior != candle:
                raise ValueError(f"line_{line}_conflicting_duplicate_bar")
            grouped[key][identity] = candle

    if not grouped:
        raise ValueError("ohlc_csv_contains_no_candles")
    return {
        key: [bars[t] for t in sorted(bars)]
        for key, bars in sorted(grouped.items())
    }


def build_reports_from_closed_ohlc_csv(
    path: str | Path, *, as_of_utc: str, max_candle_age_seconds: int = 7200,
) -> list[dict[str, Any]]:
    """Build research-only reports from verified closed-bar CSV groups."""
    groups = load_closed_ohlc_csv(path)
    reports = []
    for (symbol, timeframe), candles in groups.items():
        reports.append(build_live_technical_report(
            symbol=symbol, timeframe=timeframe, candles=candles,
            as_of_utc=as_of_utc,
            max_candle_age_seconds=max_candle_age_seconds,
            closed_candles_only=True,
        ))
    return reports
