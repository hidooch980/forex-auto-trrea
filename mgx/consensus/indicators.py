"""Small deterministic indicator helpers over closed-bar tuples.

ATR and RSI use the simple-average convention of mgx.technical_indicators so
results are comparable. EMA is computed over a bounded window so a value does
not depend on how much older history the caller happened to pass.
"""
from __future__ import annotations

import math
from statistics import median
from typing import Sequence


def true_ranges(highs: Sequence[float], lows: Sequence[float],
                closes: Sequence[float]) -> list[float]:
    """True range for bars 1..n-1 (bar 0 has no previous close and is skipped)."""
    return [max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1]))
            for i in range(1, len(closes))]


def atr(highs: Sequence[float], lows: Sequence[float], closes: Sequence[float],
        period: int) -> float | None:
    tr = true_ranges(highs, lows, closes)
    if len(tr) < period:
        return None
    return sum(tr[-period:]) / period


def atr_baseline(highs: Sequence[float], lows: Sequence[float], closes: Sequence[float],
                 period: int, lookback: int) -> tuple[float, float] | None:
    """Return (latest ATR, median of the last lookback rolling ATR values)."""
    tr = true_ranges(highs, lows, closes)
    if len(tr) < period + lookback - 1:
        return None
    values = [sum(tr[i - period + 1:i + 1]) / period
              for i in range(len(tr) - lookback, len(tr))]
    return values[-1], float(median(values))


def rsi(closes: Sequence[float], period: int) -> float | None:
    if len(closes) < period + 1:
        return None
    changes = [closes[i] - closes[i - 1] for i in range(len(closes) - period, len(closes))]
    gains = sum(max(c, 0.0) for c in changes) / period
    losses = sum(max(-c, 0.0) for c in changes) / period
    if losses == 0:
        return 100.0 if gains > 0 else 50.0
    return 100.0 - 100.0 / (1.0 + gains / losses)


def ema_last(values: Sequence[float], period: int, warmup: int = 2) -> float | None:
    """EMA over the last period*(warmup+1) values, seeded by their first-period mean."""
    window = period * (warmup + 1)
    if period < 1 or len(values) < window:
        return None
    tail = values[-window:]
    value = sum(tail[:period]) / period
    alpha = 2.0 / (period + 1.0)
    for price in tail[period:]:
        value += alpha * (price - value)
    return value


def swings(highs: Sequence[float], lows: Sequence[float], k: int,
           lookback: int) -> tuple[list[tuple[int, float]], list[tuple[int, float]]]:
    """Confirmed fractal swings: strictly beyond k bars on each side, all already closed."""
    n = len(highs)
    swing_highs: list[tuple[int, float]] = []
    swing_lows: list[tuple[int, float]] = []
    for i in range(max(k, n - lookback), n - k):
        if highs[i] > max(highs[i - k:i]) and highs[i] > max(highs[i + 1:i + k + 1]):
            swing_highs.append((i, highs[i]))
        if lows[i] < min(lows[i - k:i]) and lows[i] < min(lows[i + 1:i + k + 1]):
            swing_lows.append((i, lows[i]))
    return swing_highs, swing_lows


def pearson(xs: Sequence[float], ys: Sequence[float]) -> float | None:
    n = len(xs)
    if n != len(ys) or n < 3:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if sxx <= 0 or syy <= 0:
        return None
    value = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / math.sqrt(sxx * syy)
    return max(-1.0, min(1.0, value))
