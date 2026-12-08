"""Point-in-time economic forecast snapshots and forecast-quality scoring.

No model is trained here and no consensus is inferred from missing inputs.
Forecasts are expectations; actuals must retain their publisher provenance.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from math import sqrt
import re
from typing import Iterable

FORECAST_KINDS = {"CONSENSUS", "PROVIDER_MODEL", "CENTRAL_BANK", "MGX_INTERNAL"}
MIN_SCORE_SAMPLES = 5


class EconomicForecastError(ValueError):
    """Invalid forecast provenance, timing, unit, or scoring sample."""


def _time(value: str, field: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise EconomicForecastError(field + "_required")
    try:
        result = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise EconomicForecastError(field + "_invalid_datetime") from exc
    if result.tzinfo is None or result.utcoffset() is None:
        raise EconomicForecastError(field + "_timezone_required")
    return result.astimezone(timezone.utc)


def _number(value: str | Decimal, field: str) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise EconomicForecastError(field + "_invalid_decimal") from exc
    if not result.is_finite():
        raise EconomicForecastError(field + "_must_be_finite")
    return result


@dataclass(frozen=True)
class ForecastSnapshot:
    event_id: str
    series_id: str
    provider_id: str
    forecast_kind: str
    forecast_value: Decimal
    unit: str
    target_period: str
    captured_at_utc: str
    release_at_utc: str
    source_url: str
    sample_size: int | None = None
    forecast_low: Decimal | None = None
    forecast_high: Decimal | None = None
    actual_value: Decimal | None = None
    actual_source_url: str | None = None
    actual_published_at_utc: str | None = None
    previous_value: Decimal | None = None
    revised_previous_value: Decimal | None = None
    revision_id: str | None = None

    @property
    def surprise(self) -> Decimal | None:
        if self.actual_value is None:
            return None
        return _number(self.actual_value, "actual_value") - _number(self.forecast_value, "forecast_value")

    @property
    def surprise_direction(self) -> str:
        value = self.surprise
        if value is None:
            return "UNAVAILABLE"
        return "ABOVE_FORECAST" if value > 0 else "BELOW_FORECAST" if value < 0 else "IN_LINE"

    @property
    def source_metadata_present(self) -> bool:
        # A declared HTTPS URL is provenance metadata, not proof of authenticity.
        return bool(self.source_url.startswith("https://") and self.provider_id.strip())


@dataclass(frozen=True)
class ForecastScore:
    provider_id: str
    series_id: str
    unit: str
    sample_count: int
    mean_absolute_error: float
    root_mean_squared_error: float
    mean_error_bias: float
    status: str


@dataclass(frozen=True)
class ConsensusSummary:
    event_id: str
    series_id: str
    unit: str
    provider_count: int
    median: str
    minimum: str
    maximum: str
    dispersion: str
    status: str


def validate_forecast_snapshot(item: ForecastSnapshot) -> ForecastSnapshot:
    if not isinstance(item, ForecastSnapshot):
        raise EconomicForecastError("forecast_snapshot_required")
    for field in ("event_id", "series_id", "provider_id", "unit", "target_period", "source_url"):
        value = getattr(item, field)
        if not isinstance(value, str) or not value.strip():
            raise EconomicForecastError(field + "_required")
    if item.forecast_kind not in FORECAST_KINDS:
        raise EconomicForecastError("forecast_kind_invalid")
    if not item.source_url.startswith("https://"):
        raise EconomicForecastError("forecast_source_must_be_https")
    forecast = _number(item.forecast_value, "forecast_value")
    captured = _time(item.captured_at_utc, "captured_at_utc")
    release = _time(item.release_at_utc, "release_at_utc")
    if captured >= release:
        raise EconomicForecastError("forecast_must_be_captured_before_release")
    if item.sample_size is not None and (
        isinstance(item.sample_size, bool) or not isinstance(item.sample_size, int) or item.sample_size < 1
    ):
        raise EconomicForecastError("sample_size_must_be_positive_integer")
    low = _number(item.forecast_low, "forecast_low") if item.forecast_low is not None else None
    high = _number(item.forecast_high, "forecast_high") if item.forecast_high is not None else None
    if (low is None) != (high is None):
        raise EconomicForecastError("forecast_range_requires_both_bounds")
    if low is not None and (low > forecast or forecast > high):
        raise EconomicForecastError("forecast_value_outside_range")
    if item.actual_value is not None:
        actual = _number(item.actual_value, "actual_value")
        if not item.actual_source_url or not item.actual_source_url.startswith("https://"):
            raise EconomicForecastError("actual_requires_https_publisher_source")
        if not item.actual_published_at_utc:
            raise EconomicForecastError("actual_publication_timestamp_required")
        published = _time(item.actual_published_at_utc, "actual_published_at_utc")
        if published < release:
            raise EconomicForecastError("actual_cannot_precede_scheduled_release")
    elif item.actual_source_url or item.actual_published_at_utc:
        raise EconomicForecastError("actual_provenance_without_actual_value")
    if item.previous_value is not None:
        _number(item.previous_value, "previous_value")
    if item.revised_previous_value is not None:
        _number(item.revised_previous_value, "revised_previous_value")
        if not item.revision_id or not item.revision_id.strip():
            raise EconomicForecastError("revised_previous_requires_revision_id")
    return item


def summarize_consensus(items: Iterable[ForecastSnapshot]) -> ConsensusSummary:
    rows = tuple(validate_forecast_snapshot(item) for item in items)
    if not rows:
        raise EconomicForecastError("consensus_requires_forecasts")
    keys = {(x.event_id, x.series_id, x.unit, x.target_period) for x in rows}
    if len(keys) != 1:
        raise EconomicForecastError("consensus_must_match_event_series_unit_period")
    if len({x.provider_id for x in rows}) != len(rows):
        raise EconomicForecastError("duplicate_provider_forecast")
    values = sorted(_number(x.forecast_value, "forecast_value") for x in rows)
    middle = len(values) // 2
    median = values[middle] if len(values) % 2 else (values[middle - 1] + values[middle]) / 2
    spread = values[-1] - values[0]
    return ConsensusSummary(
        event_id=rows[0].event_id, series_id=rows[0].series_id, unit=rows[0].unit,
        provider_count=len(rows), median=format(median, "f"),
        minimum=format(values[0], "f"), maximum=format(values[-1], "f"),
        dispersion=format(spread, "f"),
        status="LOW_SAMPLE" if len(rows) < MIN_SCORE_SAMPLES else "MULTI_PROVIDER_CONSENSUS",
    )


def score_forecasts(items: Iterable[ForecastSnapshot]) -> tuple[ForecastScore, ...]:
    """Score only matured, source-attributed observations; never mix units/series/providers."""
    groups: dict[tuple[str, str, str], list[Decimal]] = {}
    for item in items:
        validate_forecast_snapshot(item)
        if item.actual_value is None:
            continue
        key = (item.provider_id, item.series_id, item.unit)
        groups.setdefault(key, []).append(
            _number(item.actual_value, "actual_value") - _number(item.forecast_value, "forecast_value")
        )
    results = []
    for (provider, series, unit), errors in sorted(groups.items()):
        n = len(errors)
        mae = sum(abs(float(x)) for x in errors) / n
        rmse = sqrt(sum(float(x * x) for x in errors) / n)
        bias = sum(float(x) for x in errors) / n
        results.append(ForecastScore(
            provider_id=provider, series_id=series, unit=unit,
            sample_count=n, mean_absolute_error=mae,
            root_mean_squared_error=rmse, mean_error_bias=bias,
            status="INSUFFICIENT_SAMPLE" if n < MIN_SCORE_SAMPLES else "DESCRIPTIVE_ONLY",
        ))
    return tuple(results)


def standardized_surprise(
    surprise: Decimal | str, historical_surprises: Iterable[Decimal | str],
    *, minimum_history: int = 20,
) -> Decimal | None:
    """Return a sample-standard-deviation z-score from prior observations only."""
    if isinstance(minimum_history, bool) or not isinstance(minimum_history, int) or minimum_history < 2:
        raise EconomicForecastError("minimum_history_must_be_at_least_two")
    current = _number(surprise, "surprise")
    history = tuple(_number(value, "historical_surprise") for value in historical_surprises)
    if len(history) < minimum_history:
        return None
    mean = sum(history, Decimal("0")) / Decimal(len(history))
    variance = sum((x - mean) ** 2 for x in history) / Decimal(len(history) - 1)
    if variance == 0:
        return None
    # Decimal square root avoids converting source values to binary float.
    return (current - mean) / variance.sqrt()
