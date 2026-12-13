"""Closed-bar market inputs for the consensus voters.

A ClosedBars object can only be built from bars whose close time is at or
before the decision time. A bar that is still forming raises LookAheadError, so
a voter has no way to read it. Spread, news and DXY inputs are plain values
supplied by the caller; this package never fetches anything.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import math
from typing import Iterable, Mapping

from mgx.consensus.model import ConsensusError
from mgx.market_structure import Candle

TF_SECONDS = {"M5": 300, "M15": 900, "M30": 1800, "H1": 3600, "H4": 14400, "D1": 86400}


class LookAheadError(ConsensusError):
    """A bar that had not closed at the decision time was supplied."""


def parse_utc(value: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ConsensusError("timestamp_required")
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise ConsensusError("timestamp_invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ConsensusError("timestamp_timezone_required")
    return parsed.astimezone(timezone.utc)


def require_aware_utc(value: datetime, name: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ConsensusError(name + "_must_be_timezone_aware_datetime")
    return value.astimezone(timezone.utc)


def _check_candle(row: Candle, index: int) -> None:
    values = (row.open, row.high, row.low, row.close)
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)
           for v in values):
        raise ConsensusError(f"candle_{index}_values_must_be_finite_numbers")
    if min(values) <= 0:
        raise ConsensusError(f"candle_{index}_prices_must_be_positive")
    if row.high < max(row.open, row.close, row.low) or row.low > min(row.open, row.close, row.high):
        raise ConsensusError(f"candle_{index}_inconsistent_range")


def closed_only(candles: Iterable[Candle], timeframe: str,
                decision_time_utc: datetime) -> tuple[Candle, ...]:
    """Return the bars of a series that were already closed at the decision time."""
    if timeframe not in TF_SECONDS:
        raise ConsensusError("timeframe_unsupported")
    decision = require_aware_utc(decision_time_utc, "decision_time_utc")
    span = timedelta(seconds=TF_SECONDS[timeframe])
    return tuple(c for c in candles if parse_utc(c.timestamp_utc) + span <= decision)


@dataclass(frozen=True)
class ClosedBars:
    timeframe: str
    decision_time_utc: datetime
    candles: tuple[Candle, ...]
    opens: tuple[datetime, ...] = field(repr=False)
    highs: tuple[float, ...] = field(repr=False)
    lows: tuple[float, ...] = field(repr=False)
    closes: tuple[float, ...] = field(repr=False)

    @classmethod
    def build(cls, timeframe: str, candles: Iterable[Candle],
              decision_time_utc: datetime) -> "ClosedBars":
        if timeframe not in TF_SECONDS:
            raise ConsensusError("timeframe_unsupported")
        decision = require_aware_utc(decision_time_utc, "decision_time_utc")
        span = timedelta(seconds=TF_SECONDS[timeframe])
        rows = tuple(candles)
        opens = []
        previous = None
        for index, row in enumerate(rows):
            if not isinstance(row, Candle):
                raise ConsensusError("candles_must_be_candle_objects")
            _check_candle(row, index)
            opened = parse_utc(row.timestamp_utc)
            if previous is not None and opened <= previous:
                raise ConsensusError("candle_timestamps_must_strictly_increase")
            if opened + span > decision:
                raise LookAheadError("bar_not_closed_at_decision_time:" + row.timestamp_utc)
            previous = opened
            opens.append(opened)
        return cls(timeframe, decision, rows, tuple(opens),
                   tuple(float(r.high) for r in rows), tuple(float(r.low) for r in rows),
                   tuple(float(r.close) for r in rows))

    def __len__(self) -> int:
        return len(self.candles)

    @property
    def last_close_time(self) -> datetime | None:
        if not self.opens:
            return None
        return self.opens[-1] + timedelta(seconds=TF_SECONDS[self.timeframe])


@dataclass(frozen=True)
class SpreadSample:
    """Spread measured at the decision instant (a quote, not a future bar)."""
    current_points: float
    point_size: float
    recent_points: tuple[float, ...] = ()


@dataclass(frozen=True)
class NewsEvent:
    event_id: str
    release_at_utc: datetime
    impact: str
    currency: str


@dataclass(frozen=True)
class NewsInput:
    """Operator-supplied calendar snapshot. as_of_utc is when it was captured."""
    as_of_utc: datetime
    events: tuple[NewsEvent, ...]


@dataclass(frozen=True)
class MarketView:
    symbol: str
    decision_time_utc: datetime
    bars: Mapping[str, ClosedBars]
    spread: SpreadSample | None = None
    news: NewsInput | None = None
    dxy: ClosedBars | None = None
    execution_timeframe: str = "M15"

    def __post_init__(self) -> None:
        decision = require_aware_utc(self.decision_time_utc, "decision_time_utc")
        if not isinstance(self.symbol, str) or not self.symbol.strip():
            raise ConsensusError("symbol_required")
        if self.execution_timeframe not in self.bars:
            raise ConsensusError("execution_timeframe_bars_required")
        series = list(self.bars.values()) + ([self.dxy] if self.dxy is not None else [])
        for bars in series:
            if bars.decision_time_utc != decision:
                raise LookAheadError("bars_built_for_a_different_decision_time")

    @property
    def execution_bars(self) -> ClosedBars:
        return self.bars[self.execution_timeframe]
