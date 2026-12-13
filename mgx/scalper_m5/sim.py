"""Offline execution simulators (tick-level and bar-level) for shadow research.

No broker connection, no order path. Costs per preregistration.json.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, asdict

import numpy as np

POINT = 0.01
CONTRACT = 100.0


@dataclass(frozen=True)
class Costs:
    commission_per_million_per_side: float = 20.0
    slippage_points: float = 5.0

    def commission(self, lots: float, price: float) -> float:
        return lots * CONTRACT * price * self.commission_per_million_per_side / 1e6


@dataclass
class Fill:
    entry_time_ms: int
    entry: float
    exit_time_ms: int
    exit: float
    reason: str  # SL / TP / TIME


@dataclass
class Trade:
    strategy: str
    side: int
    signal_time: int
    entry_time_ms: int
    exit_time_ms: int
    entry: float
    exit: float
    lots: float
    pnl: float
    reason: str

    @property
    def hold_s(self) -> float:
        return (self.exit_time_ms - self.entry_time_ms) / 1000.0


def tick_fill(t_ms, bid, ask, entry_ms, side, stop_dist, target_dist, max_hold_s, slip_pts, max_gap_s=600):
    """Resolve one trade on real ticks. Returns Fill or None (no data)."""
    i = int(np.searchsorted(t_ms, entry_ms, side="left"))
    if i >= len(t_ms) or t_ms[i] - entry_ms > max_gap_s * 1000:
        return None
    slip = slip_pts * POINT
    fill = ask[i] + slip if side > 0 else bid[i] - slip
    sl = fill - side * stop_dist
    tp = fill + side * target_dist
    end = int(np.searchsorted(t_ms, t_ms[i] + max_hold_s * 1000, side="left"))
    seg = slice(i + 1, min(end + 1, len(t_ms)))
    px = bid[seg] if side > 0 else ask[seg]
    tt = t_ms[seg]
    if side > 0:
        hit = (px <= sl) | (px >= tp)
    else:
        hit = (px >= sl) | (px <= tp)
    if hit.any():
        k = int(np.argmax(hit))
        p = px[k]
        reason = "SL" if (p <= sl if side > 0 else p >= sl) else "TP"
        return Fill(int(t_ms[i]), float(fill), int(tt[k]), float(p - side * slip), reason)
    if len(px) == 0:
        return None
    return Fill(int(t_ms[i]), float(fill), int(tt[-1]), float(px[-1] - side * slip), "TIME")


def bar_fill(b, i_entry, side, stop_dist, target_dist, max_hold_s, slip_pts):
    """Conservative bar-level resolution: bars are bid OHLC; ask = bid + bar spread.
    If SL and TP are both inside one bar, SL is assumed first."""
    if i_entry >= len(b):
        return None
    slip = slip_pts * POINT
    sp0 = b.spread_points[i_entry] * POINT
    fill = b.open[i_entry] + sp0 + slip if side > 0 else b.open[i_entry] - slip
    sl, tp = fill - side * stop_dist, fill + side * target_dist
    t0 = b.time[i_entry]
    j = i_entry
    while j < len(b) and b.time[j] < t0 + max_hold_s:
        sp = b.spread_points[j] * POINT
        lo, hi, op = (b.low[j], b.high[j], b.open[j]) if side > 0 else (b.low[j] + sp, b.high[j] + sp, b.open[j] + sp)
        if side > 0:
            if lo <= sl:
                return Fill(t0 * 1000, fill, int(b.time[j]) * 1000 + 150000, min(op, sl) - slip, "SL")
            if hi >= tp:
                return Fill(t0 * 1000, fill, int(b.time[j]) * 1000 + 150000, max(op, tp) - slip, "TP")
        else:
            if hi >= sl:
                return Fill(t0 * 1000, fill, int(b.time[j]) * 1000 + 150000, max(op, sl) + slip, "SL")
            if lo <= tp:
                return Fill(t0 * 1000, fill, int(b.time[j]) * 1000 + 150000, min(op, tp) + slip, "TP")
        j += 1
    j -= 1
    if j < i_entry:
        return None
    sp = b.spread_points[j] * POINT
    exit_px = b.close[j] - slip if side > 0 else b.close[j] + sp + slip
    return Fill(t0 * 1000, fill, (int(b.time[j]) + 300) * 1000, exit_px, "TIME")


@dataclass(frozen=True)
class Risk:
    start_equity: float = 10000.0
    risk_pct: float = 0.25
    daily_loss_lock_pct: float = 1.0
    max_dd_lock_pct: float = 5.0


def lots_for(equity: float, stop_dist: float, risk: Risk) -> float:
    if stop_dist <= 0:
        return 0.0
    raw = equity * risk.risk_pct / 100.0 / (stop_dist * CONTRACT)
    return math.floor(raw / 0.01 + 1e-9) * 0.01


def run_portfolio(signals, fill_fn, costs: Costs, risk: Risk = Risk()):
    """Sequential one-position-at-a-time account. fill_fn(sig) -> Fill|None."""
    eq = peak = risk.start_equity
    day, day_start, day_pnl = None, eq, 0.0
    busy_until_ms = -1
    trades: list[Trade] = []
    for s in sorted(signals, key=lambda x: x.signal_time):
        d = s.signal_time // 86400
        if d != day:
            day, day_start, day_pnl = d, eq, 0.0
        if s.signal_time * 1000 < busy_until_ms:
            continue
        if day_pnl <= -risk.daily_loss_lock_pct / 100.0 * day_start:
            continue
        if eq <= peak * (1 - risk.max_dd_lock_pct / 100.0):
            break
        lots = lots_for(eq, s.stop_dist, risk)
        if lots < 0.01:
            continue
        f = fill_fn(s)
        if f is None:
            continue
        gross = s.side * (f.exit - f.entry) * CONTRACT * lots
        pnl = gross - costs.commission(lots, f.entry) - costs.commission(lots, f.exit)
        eq += pnl
        peak = max(peak, eq)
        day_pnl += pnl
        busy_until_ms = f.exit_time_ms
        trades.append(Trade(s.strategy, s.side, s.signal_time, f.entry_time_ms, f.exit_time_ms,
                            f.entry, f.exit, lots, pnl, f.reason))
    return trades


def metrics(trades, start_equity: float = 10000.0) -> dict:
    n = len(trades)
    pnl = np.array([t.pnl for t in trades]) if n else np.zeros(0)
    gp, gl = pnl[pnl > 0].sum(), -pnl[pnl < 0].sum()
    eq = start_equity + np.cumsum(pnl) if n else np.array([start_equity])
    peak = np.maximum.accumulate(np.concatenate(([start_equity], eq)))
    dd = ((peak[1:] - eq) / peak[1:]).max() * 100 if n else 0.0
    holds = np.array([t.hold_s for t in trades]) if n else np.zeros(0)
    win_lt30 = sum(1 for t in trades if t.hold_s < 30 and t.pnl > 0)
    return {
        "trades": n,
        "win_rate_pct": round(float((pnl > 0).mean() * 100), 1) if n else 0.0,
        "profit_factor": round(float(gp / gl), 3) if gl > 0 else (None if gp == 0 else float("inf")),
        "net_usd": round(float(pnl.sum()), 2),
        "expectancy_usd": round(float(pnl.mean()), 2) if n else 0.0,
        "max_dd_pct": round(float(dd), 2),
        "avg_hold_s": round(float(holds.mean()), 1) if n else 0.0,
        "median_hold_s": round(float(np.median(holds)), 1) if n else 0.0,
        "pct_hold_lt_30s": round(float((holds < 30).mean() * 100), 1) if n else 0.0,
        "pct_profitable_hold_lt_30s": round(win_lt30 / n * 100, 1) if n else 0.0,
        "exit_reasons": {r: sum(1 for t in trades if t.reason == r) for r in ("SL", "TP", "TIME")},
    }


def passes(m: dict, th: dict) -> bool:
    pf = m["profit_factor"]
    return (m["trades"] >= th["trades_min"] and pf is not None and pf >= th["profit_factor_min"]
            and m["expectancy_usd"] >= th["expectancy_usd_min"] and m["max_dd_pct"] <= th["max_dd_pct_max"])


def trade_rows(trades):
    return [dict(asdict(t), hold_s=t.hold_s) for t in trades]
