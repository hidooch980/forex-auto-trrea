"""Deterministic synthetic bars for tests and examples.

These are generated numbers, never market data. Nothing measured on them says
anything about XAUUSD or about profitability.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import random
from typing import Sequence

from mgx.consensus.market import (
    ClosedBars, MarketView, NewsInput, SpreadSample, TF_SECONDS, closed_only, parse_utc,
)
from mgx.market_structure import Candle


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def synthetic_series(count: int, start: datetime, timeframe: str = "M15", start_price: float = 2000.0,
                     drift: float = 0.0, noise: float = 1.0, seed: int = 1) -> list[Candle]:
    rng = random.Random(seed)
    step = timedelta(seconds=TF_SECONDS[timeframe])
    price, rows = start_price, []
    for i in range(count):
        close = price + drift + noise * rng.gauss(0.0, 1.0)
        high = max(price, close) + abs(rng.gauss(0.0, 0.5)) * noise
        low = min(price, close) - abs(rng.gauss(0.0, 0.5)) * noise
        rows.append(Candle(_iso(start + step * i), round(price, 2), round(high, 2),
                           round(low, 2), round(close, 2), 100.0))
        price = close
    return rows


def resample(candles: Sequence[Candle], source_tf: str, target_tf: str) -> list[Candle]:
    """Aggregate to a coarser timeframe; incomplete leading or trailing groups are dropped."""
    source, target = TF_SECONDS[source_tf], TF_SECONDS[target_tf]
    per_group = target // source
    groups: dict[int, list[Candle]] = {}
    for c in candles:
        groups.setdefault(int(parse_utc(c.timestamp_utc).timestamp()) // target, []).append(c)
    out = []
    for key in sorted(groups):
        rows = groups[key]
        if len(rows) != per_group:
            continue
        out.append(Candle(_iso(datetime.fromtimestamp(key * target, tz=timezone.utc)),
                          rows[0].open, max(r.high for r in rows), min(r.low for r in rows),
                          rows[-1].close, sum(r.volume for r in rows)))
    return out


def build_view(m15: Sequence[Candle], decision_time: datetime, *, dxy_h1: Sequence[Candle] | None = None,
               spread: SpreadSample | None = None, news: NewsInput | None = None,
               symbol: str = "XAUUSD") -> MarketView:
    """Slice every timeframe to the bars closed at decision_time, then build the view."""
    bars = {"M15": ClosedBars.build("M15", closed_only(m15, "M15", decision_time), decision_time)}
    for tf in ("H1", "H4"):
        bars[tf] = ClosedBars.build(tf, closed_only(resample(m15, "M15", tf), tf, decision_time),
                                    decision_time)
    dxy = ClosedBars.build("H1", closed_only(dxy_h1, "H1", decision_time), decision_time) \
        if dxy_h1 is not None else None
    return MarketView(symbol, decision_time, bars, spread, news, dxy)


WICKS = (0.9, 0.4, 0.7, 0.3, 0.6)


def staircase(count: int, start: datetime, pattern: Sequence[float], timeframe: str = "M15",
              start_price: float = 2000.0, wicks: Sequence[float] = WICKS) -> list[Candle]:
    """Repeat a fixed close-to-close change pattern: fully reproducible swings and trend."""
    step = timedelta(seconds=TF_SECONDS[timeframe])
    price, rows = start_price, []
    for i in range(count):
        close = price + pattern[i % len(pattern)]
        up, down = wicks[i % len(wicks)], wicks[(i * 3 + 1) % len(wicks)]
        rows.append(Candle(_iso(start + step * i), round(price, 2),
                           round(max(price, close) + up, 2), round(min(price, close) - down, 2),
                           round(close, 2), 100.0))
        price = close
    return rows


def inverse_series(candles: Sequence[Candle], base: float = 100.0, scale: float = 0.01,
                   reference: float = 2000.0) -> list[Candle]:
    """A series that moves exactly opposite to the input (a perfect inverse correlation)."""
    def f(x: float) -> float:
        return round(base - scale * (x - reference), 4)
    return [Candle(c.timestamp_utc, f(c.open), f(c.low), f(c.high), f(c.close), c.volume)
            for c in candles]
