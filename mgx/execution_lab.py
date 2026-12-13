"""Offline-first broker execution analysis from user-supplied CSV samples.

No broker/API/network access. Every row must identify its source dataset.
Metrics are descriptive sample statistics, not a guarantee of future fills.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import csv
import io
import math
from statistics import mean, median
from typing import Iterable


REQUIRED_COLUMNS = {
    "broker_id", "dataset_id", "timestamp_utc", "symbol", "account_type",
    "session", "event_window", "side", "bid", "ask", "point_size",
    "requested_price", "fill_price", "fill_status", "latency_ms",
}
VALID_SIDES = {"buy", "sell"}
VALID_STATUSES = {"filled", "partial", "rejected", "requote"}


class ExecutionDataError(ValueError):
    """Raised when an execution observation is incomplete or invalid."""


@dataclass(frozen=True)
class ExecutionObservation:
    broker_id: str
    dataset_id: str
    timestamp_utc: str
    symbol: str
    account_type: str
    session: str
    event_window: str
    side: str
    bid: float
    ask: float
    point_size: float
    requested_price: float
    fill_price: float | None
    fill_status: str
    latency_ms: float


@dataclass(frozen=True)
class ExecutionMetrics:
    broker_id: str
    dataset_ids: tuple[str, ...]
    stratum: tuple[str, str, str, str]
    observations: int
    filled: int
    partial: int
    rejected: int
    requotes: int
    fill_rate_percent: float
    reject_rate_percent: float
    requote_rate_percent: float
    spread_median_points: float
    spread_p95_points: float
    adverse_slippage_mean_points: float | None
    adverse_slippage_median_points: float | None
    adverse_slippage_p95_points: float | None
    latency_median_ms: float
    latency_p95_ms: float


def _utc(value: str) -> datetime:
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, ValueError) as exc:
        raise ExecutionDataError("timestamp_utc must be ISO-8601 UTC") from exc
    if dt.tzinfo is None or dt.utcoffset() != timezone.utc.utcoffset(dt):
        raise ExecutionDataError("timestamp_utc must include UTC timezone")
    return dt.astimezone(timezone.utc)


def _number(row: dict[str, str], key: str, *, optional: bool = False) -> float | None:
    raw = row.get(key, "")
    if optional and raw == "":
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError) as exc:
        raise ExecutionDataError(f"{key} must be numeric") from exc
    if not math.isfinite(value):
        raise ExecutionDataError(f"{key} must be finite")
    return value


def parse_csv(text: str) -> tuple[ExecutionObservation, ...]:
    if not isinstance(text, str) or not text.strip():
        raise ExecutionDataError("CSV content is empty")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames or any(not isinstance(name, str) or not name for name in reader.fieldnames):
        raise ExecutionDataError("CSV header is invalid")
    if len(reader.fieldnames) != len(set(reader.fieldnames)):
        raise ExecutionDataError("CSV header contains duplicate columns")
    if not REQUIRED_COLUMNS.issubset(set(reader.fieldnames)):
        missing = sorted(REQUIRED_COLUMNS - set(reader.fieldnames))
        raise ExecutionDataError(f"missing CSV columns: {', '.join(missing)}")
    rows: list[ExecutionObservation] = []
    for line, row in enumerate(reader, start=2):
        try:
            if None in row or any(row.get(field) is None for field in REQUIRED_COLUMNS):
                raise ExecutionDataError("CSV row has missing or extra cells")
            for field in ("broker_id", "dataset_id", "symbol", "account_type", "session", "event_window"):
                if not isinstance(row.get(field), str) or not row[field].strip():
                    raise ExecutionDataError(f"{field} is required")
            _utc(row["timestamp_utc"])
            if not isinstance(row.get("side"), str) or not isinstance(row.get("fill_status"), str):
                raise ExecutionDataError("side and fill_status must be text")
            side = row["side"].strip().lower()
            status = row["fill_status"].strip().lower()
            if side not in VALID_SIDES or status not in VALID_STATUSES:
                raise ExecutionDataError("side or fill_status has unsupported value")
            bid, ask = _number(row, "bid"), _number(row, "ask")
            point = _number(row, "point_size")
            requested = _number(row, "requested_price")
            fill = _number(row, "fill_price", optional=True)
            latency = _number(row, "latency_ms")
            if bid <= 0 or ask < bid or point <= 0 or requested <= 0 or latency < 0:
                raise ExecutionDataError("prices, point_size or latency are outside valid bounds")
            if status in {"filled", "partial"} and fill is None:
                raise ExecutionDataError("filled/partial rows require fill_price")
            if status in {"rejected", "requote"} and fill is not None:
                raise ExecutionDataError("rejected/requote rows must not claim a fill_price")
            rows.append(ExecutionObservation(
                broker_id=row["broker_id"].strip(), dataset_id=row["dataset_id"].strip(),
                timestamp_utc=row["timestamp_utc"].strip(), symbol=row["symbol"].strip(),
                account_type=row["account_type"].strip(), session=row["session"].strip(),
                event_window=row["event_window"].strip(), side=side, bid=bid, ask=ask,
                point_size=point, requested_price=requested, fill_price=fill,
                fill_status=status, latency_ms=latency,
            ))
        except (ExecutionDataError, TypeError, AttributeError) as exc:
            raise ExecutionDataError(f"CSV line {line}: {exc}") from exc
    if not rows:
        raise ExecutionDataError("CSV contains no execution observations")
    return tuple(rows)


def _percentile(values: list[float], percentile: float) -> float:
    ordered = sorted(values)
    if not ordered:
        raise ValueError("percentile requires values")
    position = (len(ordered) - 1) * percentile
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def _stratum(row: ExecutionObservation) -> tuple[str, str, str, str]:
    return (row.symbol, row.account_type, row.session, row.event_window)


def summarize(rows: Iterable[ExecutionObservation]) -> tuple[ExecutionMetrics, ...]:
    grouped: dict[tuple[str, tuple[str, str, str, str]], list[ExecutionObservation]] = {}
    for row in rows:
        grouped.setdefault((row.broker_id, _stratum(row)), []).append(row)
    results = []
    for (broker_id, stratum), group in sorted(grouped.items()):
        total = len(group)
        filled_rows = [r for r in group if r.fill_status == "filled"]
        partial_rows = [r for r in group if r.fill_status == "partial"]
        rejected = sum(r.fill_status == "rejected" for r in group)
        requotes = sum(r.fill_status == "requote" for r in group)
        spreads = [(r.ask - r.bid) / r.point_size for r in group]
        slippage = [
            ((r.fill_price - r.requested_price) if r.side == "buy"
             else (r.requested_price - r.fill_price)) / r.point_size
            for r in group if r.fill_price is not None
        ]
        latencies = [r.latency_ms for r in group]
        results.append(ExecutionMetrics(
            broker_id=broker_id,
            dataset_ids=tuple(sorted({r.dataset_id for r in group})),
            stratum=stratum,
            observations=total,
            filled=len(filled_rows),
            partial=len(partial_rows),
            rejected=rejected,
            requotes=requotes,
            fill_rate_percent=round((len(filled_rows) + len(partial_rows)) / total * 100, 4),
            reject_rate_percent=round(rejected / total * 100, 4),
            requote_rate_percent=round(requotes / total * 100, 4),
            spread_median_points=round(median(spreads), 6),
            spread_p95_points=round(_percentile(spreads, 0.95), 6),
            adverse_slippage_mean_points=round(mean(slippage), 6) if slippage else None,
            adverse_slippage_median_points=round(median(slippage), 6) if slippage else None,
            adverse_slippage_p95_points=round(_percentile(slippage, 0.95), 6) if slippage else None,
            latency_median_ms=round(median(latencies), 4),
            latency_p95_ms=round(_percentile(latencies, 0.95), 4),
        ))
    return tuple(results)


def compare_brokers(
    rows: Iterable[ExecutionObservation], *, minimum_samples_per_broker: int = 30,
) -> dict:
    """Compare only identical strata; suppress ranking below sample threshold."""
    if (isinstance(minimum_samples_per_broker, bool)
            or not isinstance(minimum_samples_per_broker, int)
            or minimum_samples_per_broker < 1):
        raise ValueError("minimum_samples_per_broker must be a positive integer")
    materialized = tuple(rows)
    metrics = summarize(materialized)
    by_stratum: dict[tuple[str, str, str, str], list[ExecutionMetrics]] = {}
    for item in metrics:
        by_stratum.setdefault(item.stratum, []).append(item)
    comparisons = []
    for stratum, candidates in sorted(by_stratum.items()):
        brokers = {item.broker_id for item in candidates}
        if len(brokers) < 2:
            continue
        sample_counts = {item.broker_id: item.observations for item in candidates}
        comparable = all(n >= minimum_samples_per_broker for n in sample_counts.values())
        comparisons.append({
            "stratum": stratum,
            "sample_counts": sample_counts,
            "comparable": comparable,
            "ranking_permitted": False,
            "reason": (
                "Descriptive metrics only; no composite ranking is defined."
                if comparable else "Insufficient sample size for every broker in this stratum."
            ),
            "metrics": candidates,
        })
    return {
        "schema_version": "1.0",
        "source_mode": "user_supplied_csv_only",
        "brokers": sorted({row.broker_id for row in materialized}),
        "dataset_ids": sorted({row.dataset_id for row in materialized}),
        "minimum_samples_per_broker": minimum_samples_per_broker,
        "comparisons": tuple(comparisons),
        "warnings": (
            "Samples are observational and may contain selection bias.",
            "Compare only identical symbol, account type, session and event-window strata.",
            "Results do not predict future execution or certify a broker.",
            "No missing observation is treated as a successful fill.",
        ),
    }
