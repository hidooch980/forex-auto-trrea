"""Explicit OHLCV data-quality diagnostics; never silently repairs or drops rows."""
from __future__ import annotations
from datetime import datetime, timezone
from math import isfinite
from statistics import median
from typing import Iterable
from mgx.market_structure import Candle, MarketStructureError, validate_candles


def _timestamp(value: str) -> datetime:
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, ValueError) as exc:
        raise MarketStructureError("invalid UTC timestamp in data-quality input") from exc
    if dt.tzinfo is None or dt.utcoffset() != timezone.utc.utcoffset(dt):
        raise MarketStructureError("data-quality timestamps must be UTC")
    return dt.astimezone(timezone.utc)


def diagnose_candle_quality(
    candles: Iterable[Candle],
    *,
    expected_interval_seconds: int,
    interval_tolerance_seconds: int = 2,
    outlier_range_multiple: float = 8.0,
) -> dict:
    """Report gaps, zero-volume bars and robust range outliers without modifying data.

    expected_interval_seconds must match the source timeframe's bar cadence.
    Session closures, holidays and DST must be accounted for by the caller;
    otherwise expected market closures will correctly appear as unexplained gaps.
    """
    rows = validate_candles(candles)
    if isinstance(expected_interval_seconds, bool) or not isinstance(expected_interval_seconds, int) or expected_interval_seconds <= 0:
        raise MarketStructureError("expected_interval_seconds must be a positive integer")
    if isinstance(interval_tolerance_seconds, bool) or not isinstance(interval_tolerance_seconds, int) or interval_tolerance_seconds < 0:
        raise MarketStructureError("interval_tolerance_seconds must be a nonnegative integer")
    if (isinstance(outlier_range_multiple, bool)
            or not isinstance(outlier_range_multiple, (int, float))
            or not isfinite(outlier_range_multiple)
            or not 1.0 <= outlier_range_multiple <= 100.0):
        raise MarketStructureError("outlier_range_multiple must be between 1 and 100")

    times = [_timestamp(row.timestamp_utc) for row in rows]
    gaps = []
    for i in range(1, len(times)):
        delta = (times[i] - times[i-1]).total_seconds()
        if abs(delta - expected_interval_seconds) > interval_tolerance_seconds:
            estimated_missing = max(0, round(delta / expected_interval_seconds) - 1)
            gaps.append({
                "after_index": i-1, "before_index": i,
                "observed_seconds": delta,
                "expected_seconds": expected_interval_seconds,
                "estimated_missing_bars": estimated_missing,
                "classification": "long_gap" if delta > expected_interval_seconds else "short_or_irregular_interval",
            })

    ranges = [row.high - row.low for row in rows]
    baseline = median(ranges)
    outliers = []
    if baseline > 0:
        for i, value in enumerate(ranges):
            if value > baseline * outlier_range_multiple:
                outliers.append({
                    "index": i, "range": value,
                    "multiple_of_median_range": value / baseline,
                    "classification": "range_outlier_review_required",
                })

    zero_volume = [i for i, row in enumerate(rows) if row.volume == 0]
    zero_fraction = len(zero_volume) / len(rows)
    warnings = [
        "No rows were deleted, interpolated, or repaired.",
        "Expected session closures, holidays and DST must be modeled by the caller.",
        "Volume semantics must be documented; OTC FX volume may be tick volume.",
    ]
    if baseline == 0:
        warnings.append("Median candle range is zero; range outlier detection is unavailable.")
    return {
        "status": "review_required" if gaps or outliers else "no_anomaly_detected_by_configured_checks",
        "candle_count": len(rows),
        "expected_interval_seconds": expected_interval_seconds,
        "gap_count": len(gaps),
        "gaps": gaps,
        "median_high_low_range": baseline,
        "range_outlier_count": len(outliers),
        "range_outliers": outliers,
        "zero_volume_count": len(zero_volume),
        "zero_volume_fraction": zero_fraction,
        "zero_volume_indices": zero_volume,
        "data_modified": False,
        "warnings": warnings,
    }
