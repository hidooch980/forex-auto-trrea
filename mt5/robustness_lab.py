"""MGX V4.1 research prototype: paired, seeded time-block bootstrap."""
from __future__ import annotations

import argparse
from datetime import timedelta
import csv
import hashlib
import json
import math
from pathlib import Path
from random import Random
import sys

from crisis_replay import load_replay_inputs

MAX_WORK = 5_000_000


def day_grid(start, end):
    return (end - timedelta(microseconds=1)).date().toordinal() - start.date().toordinal() + 1


def nearest_rank(samples, quantile):
    ordered = sorted(samples)
    return ordered[max(0, math.ceil(len(ordered) * quantile) - 1)]


def path_stats(daily_pnl, equity):
    current = peak = equity
    drawdown = 0.0
    for pnl in daily_pnl:
        current += pnl
        peak = max(peak, current)
        drawdown = max(drawdown, (peak - current) / peak)
    return current - equity, drawdown


def block_indices(days, block_days, rng):
    """Moving block resampling: keep adjacent sessions together per block."""
    indices = []
    while len(indices) < days:
        start = rng.randrange(days - block_days + 1)
        indices.extend(range(start, start + min(block_days, days - len(indices))))
    return indices


def bootstrap(manifest_path, trades_path, costs_path, *, seed, simulations, block_days,
              min_active_days, drawdown_limit, max_loss_probability, max_breach_probability):
    if (type(seed) is not int or not 0 <= seed <= 2**64 - 1
            or type(simulations) is not int or not 100 <= simulations <= 10_000
            or type(block_days) is not int or not 1 <= block_days <= 30
            or type(min_active_days) is not int or not 2 <= min_active_days <= 366
            or any(type(x) not in (int, float) or not math.isfinite(x) or not 0 < x <= 1
                   for x in (drawdown_limit, max_loss_probability, max_breach_probability))):
        raise ValueError("invalid explicit bootstrap policy")
    blobs, cfg, start, end, groups, extra = load_replay_inputs(manifest_path, trades_path, costs_path)
    days = day_grid(start, end)
    if days > 2000 or days * simulations * len(groups) > MAX_WORK:
        raise ValueError("replay exceeds the bounded simulation budget")
    if block_days > days:
        raise ValueError("time block cannot be larger than the frozen window")

    by_strategy = {}
    stats = {}
    for sid, trades in groups.items():
        days_with_trades = set()
        pnl = [0.0] * days
        for trade in trades:
            day = (trade.exit_time_utc.date() - start.date()).days
            days_with_trades.add(day)
            pnl[day] += trade.net_pnl - extra[(sid, trade.trade_id)]
        adequate = len(trades) >= cfg["min_sample"] and len(days_with_trades) >= min_active_days
        stats[sid] = {"strategy_id": sid, "trade_count": len(trades), "active_days": len(days_with_trades),
                      "status": "INSUFFICIENT_SAMPLE", "estimates": None}
        if adequate:
            by_strategy[sid] = pnl

    results = {sid: ([], []) for sid in by_strategy}
    rng = Random(seed)
    if by_strategy:
        for _ in range(simulations):
            # Apply the same sampled calendar blocks to all strategies.
            indices = block_indices(days, block_days, rng)
            for sid, pnl in by_strategy.items():
                net, dd = path_stats((pnl[i] for i in indices), cfg["starting_equity"])
                results[sid][0].append(net)
                results[sid][1].append(dd)
    for sid, (nets, drawdowns) in results.items():
        loss = sum(x <= 0 for x in nets) / simulations
        breach = sum(x >= drawdown_limit for x in drawdowns) / simulations
        negatives = []
        if loss > max_loss_probability:
            negatives.append("NONPOSITIVE_PNL_RATE_OVER_LIMIT")
        if breach > max_breach_probability:
            negatives.append("DRAWDOWN_BREACH_RATE_OVER_LIMIT")
        stats[sid].update(status="NO_TRADE" if negatives else "RESEARCH_REVIEW_REQUIRED",
                          reasons=negatives, estimates={
                              "nonpositive_pnl_fraction": loss,
                              "drawdown_breach_fraction": breach,
                              "net_pnl_p05": nearest_rank(nets, 0.05),
                              "net_pnl_median": nearest_rank(nets, 0.5),
                              "max_daily_realized_drawdown_p95": nearest_rank(drawdowns, 0.95),
                          })
    reviewable = [sid for sid, report in stats.items() if report["status"] == "RESEARCH_REVIEW_REQUIRED"]
    missing_sample = len(by_strategy) != len(groups)
    return {
        "schema": "mgx-v4-block-bootstrap-v1", "scenario": cfg,
        "input_sha256": {name: hashlib.sha256(raw).hexdigest() for name, raw in blobs.items()},
        "provenance_verified": False, "simulations": simulations, "seed": seed,
        "frozen_calendar_days": days, "block_days": block_days, "min_active_days": min_active_days,
        "drawdown_limit_fraction": drawdown_limit, "max_loss_probability": max_loss_probability,
        "max_breach_probability": max_breach_probability, "strategies": list(stats.values()),
        "no_trade_baseline": {"trade_count": 0, "net_pnl": 0, "max_realized_drawdown": 0},
        "diagnostic_status": "RESEARCH_REVIEW_REQUIRED" if reviewable and not missing_sample else "NO_TRADE",
        "reason": ("INSUFFICIENT_SAMPLE" if missing_sample else "REVIEW_NEEDED_NOT_AUTHORIZED"
                   if reviewable else "NO_CANDIDATE_MEETS_RESEARCH_LIMITS"),
        "execution_allowed": False, "promotion_allowed": False,
        "limitations": [
            "Resampled frequencies are conditional on supplied closed trades and costs, not future probabilities.",
            "Daily realized equity excludes open drawdown, margin, missed fills, and intraday loss limits.",
            "Bootstrap exercise is not external validation; independent holdout and review remain required.",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("manifest", "trades", "costs"):
        parser.add_argument("--" + flag, required=True, type=Path)
    for flag in ("seed", "simulations", "block-days", "min-active-days"):
        parser.add_argument("--" + flag, required=True, type=int)
    for flag in ("drawdown-limit", "max-loss-probability", "max-breach-probability"):
        parser.add_argument("--" + flag, required=True, type=float)
    try:
        result = bootstrap(**{k if k not in ("manifest", "trades", "costs") else k + "_path": v
                              for k, v in vars(parser.parse_args()).items()})
        print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))
        return 0
    except (ValueError, TypeError, OSError, csv.Error, UnicodeError) as exc:
        print(f"Bootstrap rejected: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
