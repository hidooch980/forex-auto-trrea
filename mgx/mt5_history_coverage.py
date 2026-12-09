"""Conservative UTC coverage summary for offline MT5 deal exports."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Iterable


class HistoryCoverageError(ValueError):
    """Invalid period or deal timestamp in a history coverage assessment."""


def _utc(value: str, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise HistoryCoverageError(f"{field}_required")
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise HistoryCoverageError(f"{field}_must_be_iso8601") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise HistoryCoverageError(f"{field}_must_include_timezone")
    return parsed.astimezone(timezone.utc)


def summarize_history_coverage(deal_times: Iterable[str], period_start: str,
                               period_end: str) -> dict:
    """Compare observed epoch-second deal times with the operator-declared UTC interval.

    This measures only the rows supplied. It cannot prove the broker export filter
    was applied correctly, that no deals are missing, or that the interval is complete.
    """
    start = _utc(period_start, "period_start")
    end = _utc(period_end, "period_end")
    if end <= start:
        raise HistoryCoverageError("period_end_must_be_after_period_start")
    observed = []
    for index, raw in enumerate(deal_times, 1):
        try:
            if not isinstance(raw, str) or not raw.strip() or not raw.strip().isdigit():
                raise ValueError
            stamp = datetime.fromtimestamp(int(raw.strip()), tz=timezone.utc)
        except (ValueError, OverflowError, OSError):
            raise HistoryCoverageError(f"deal_time_{index}_must_be_epoch_seconds") from None
        observed.append(stamp)
    outside = [stamp for stamp in observed if stamp < start or stamp > end]
    inside = [stamp for stamp in observed if start <= stamp <= end]
    return {
        "status": "OBSERVED_ROWS_WITHIN_DECLARED_PERIOD" if not outside and inside
                  else "NO_OBSERVED_DEALS" if not observed
                  else "OBSERVED_DEALS_OUTSIDE_DECLARED_PERIOD" if outside
                  else "NO_OBSERVED_DEALS_WITHIN_DECLARED_PERIOD",
        "declared_period_start_utc": start.isoformat().replace("+00:00", "Z"),
        "declared_period_end_utc": end.isoformat().replace("+00:00", "Z"),
        "observed_deals": len(observed),
        "observed_within_period": len(inside),
        "observed_outside_period": len(outside),
        "first_observed_deal_utc": min(observed).isoformat().replace("+00:00", "Z") if observed else None,
        "last_observed_deal_utc": max(observed).isoformat().replace("+00:00", "Z") if observed else None,
        "outside_period_examples_utc": [x.isoformat().replace("+00:00", "Z") for x in outside[:20]],
        "completeness": "NOT_VERIFIED",
        "gap_detection": "NOT_POSSIBLE_FROM_DEAL_ROWS_ALONE",
    }
