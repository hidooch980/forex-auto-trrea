"""Descriptive performance drift gate for ASI offline research."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import math


@dataclass(frozen=True)
class DriftPolicy:
    min_trades: int
    min_active_days: int
    max_expectancy_drop_r: float
    max_nonpositive_increase: float
    max_realized_drawdown: float

    def __post_init__(self):
        if (type(self.min_trades) is not int or not 2 <= self.min_trades <= 100_000
                or type(self.min_active_days) is not int or not 2 <= self.min_active_days <= 1000
                or not _bounded(self.max_expectancy_drop_r, 100)
                or not _bounded(self.max_nonpositive_increase, 1)
                or not _bounded(self.max_realized_drawdown, 1)):
            raise ValueError("invalid frozen drift policy")


def _bounded(value, maximum):
    return type(value) in (int, float) and 0 < value <= maximum


def window_summary(trades, extra, starting_equity, policy):
    """Report one window's stressed, realized outcomes; no estimated fills."""
    if not math.isfinite(starting_equity) or starting_equity <= 0:
        raise ValueError("invalid starting equity")
    times = defaultdict(list)
    days = set()
    outcomes, scores = [], []
    for trade in trades:
        pnl = trade.net_pnl - extra[(trade.strategy_id, trade.trade_id)]
        risk = trade.initial_risk_cash
        if not math.isfinite(pnl) or not math.isfinite(risk) or risk <= 0:
            raise ValueError("invalid closed-trade evidence")
        days.add(trade.exit_time_utc.date())
        outcomes.append(pnl)
        scores.append(pnl / risk)
        times[trade.exit_time_utc].append(pnl)
    enough = len(outcomes) >= policy.min_trades and len(days) >= policy.min_active_days
    result = {"trade_count": len(outcomes), "active_days": len(days),
              "adequate": enough, "net_pnl": None, "mean_r": None,
              "nonpositive_trade_fraction": None, "max_closed_realized_drawdown": None}
    if not enough:
        return result

    current = peak = starting_equity
    drawdown = 0.0
    for timestamp in sorted(times):
        # Sum simultaneous closes as a group rather than inventing intratimestamp ordering.
        current += math.fsum(times[timestamp])
        peak = max(peak, current)
        drawdown = max(drawdown, (peak - current) / peak)
    result.update(net_pnl=math.fsum(outcomes), mean_r=math.fsum(scores) / len(scores),
                  nonpositive_trade_fraction=sum(pnl <= 0 for pnl in outcomes) / len(outcomes),
                  max_closed_realized_drawdown=drawdown)
    return result


def compare_windows(reference, observed, policy):
    """Apply configured thresholds, not a significance test or confidence estimate."""
    if not reference["adequate"] or not observed["adequate"]:
        return {"status": "INSUFFICIENT_SAMPLE", "reasons": ["INSUFFICIENT_ACTIVE_EVIDENCE"],
                "expectancy_drop_r": None, "nonpositive_fraction_increase": None}
    drop = reference["mean_r"] - observed["mean_r"]
    increase = observed["nonpositive_trade_fraction"] - reference["nonpositive_trade_fraction"]
    reasons = []
    if drop >= policy.max_expectancy_drop_r:
        reasons.append("MEAN_R_DETERIORATION")
    if increase >= policy.max_nonpositive_increase:
        reasons.append("NONPOSITIVE_FRACTION_DETERIORATION")
    if observed["max_closed_realized_drawdown"] >= policy.max_realized_drawdown:
        reasons.append("REALIZED_DRAWDOWN_LIMIT")
    return {"status": "DRIFT_FLAGGED" if reasons else "NO_THRESHOLD_BREACH",
            "reasons": reasons, "expectancy_drop_r": drop,
            "nonpositive_fraction_increase": increase}
