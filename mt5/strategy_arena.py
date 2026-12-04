"""Offline research-only strategy comparison for normalized closed-trade CSV exports.

Expected columns: trade_id,strategy_id,exit_time_utc,net_pnl,initial_risk_cash
No broker connection, order execution, network access, or automatic promotion.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable


@dataclass(frozen=True)
class ClosedTrade:
    trade_id: str
    strategy_id: str
    exit_time_utc: datetime
    net_pnl: float
    initial_risk_cash: float

    @property
    def r_multiple(self) -> float:
        return self.net_pnl / self.initial_risk_cash


def _parse_utc(value: str) -> datetime:
    normalized = value.strip().replace("Z", "+00:00")
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("exit_time_utc must include an explicit timezone offset")
    return parsed.astimezone(timezone.utc)


def load_trades_csv(path: str | Path) -> list[ClosedTrade]:
    required = {"trade_id", "strategy_id", "exit_time_utc", "net_pnl", "initial_risk_cash"}
    trades: list[ClosedTrade] = []
    seen: set[tuple[str, str]] = set()
    with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None or not required.issubset(set(reader.fieldnames)):
            missing = sorted(required - set(reader.fieldnames or []))
            raise ValueError(f"CSV missing required columns: {', '.join(missing)}")
        for line_number, row in enumerate(reader, start=2):
            trade_id = (row.get("trade_id") or "").strip()
            strategy_id = (row.get("strategy_id") or "").strip()
            if not trade_id or not strategy_id:
                raise ValueError(f"line {line_number}: trade_id and strategy_id are required")
            key = (strategy_id, trade_id)
            if key in seen:
                raise ValueError(f"line {line_number}: duplicate trade identity {key}")
            seen.add(key)
            try:
                pnl = float(row["net_pnl"])
                risk = float(row["initial_risk_cash"])
                exit_time = _parse_utc(row["exit_time_utc"])
            except (AttributeError, TypeError, ValueError) as exc:
                raise ValueError(f"line {line_number}: invalid trade value: {exc}") from exc
            if not math.isfinite(pnl) or not math.isfinite(risk) or risk <= 0:
                raise ValueError(f"line {line_number}: PnL must be finite and initial risk must be positive")
            trades.append(ClosedTrade(trade_id, strategy_id, exit_time, pnl, risk))
    return trades


def evaluate_strategy(
    trades: Iterable[ClosedTrade],
    *,
    starting_equity: float = 10_000.0,
    min_sample: int = 30,
) -> dict:
    rows = sorted(trades, key=lambda trade: (trade.exit_time_utc, trade.trade_id))
    if not rows:
        raise ValueError("at least one closed trade is required")
    strategy_ids = {row.strategy_id for row in rows}
    if len(strategy_ids) != 1:
        raise ValueError("evaluate_strategy accepts exactly one strategy_id")
    seen_ids: set[str] = set()
    for row in rows:
        if not row.trade_id or not row.strategy_id:
            raise ValueError("trade_id and strategy_id are required")
        if row.trade_id in seen_ids:
            raise ValueError(f"duplicate trade_id: {row.trade_id}")
        seen_ids.add(row.trade_id)
        if not math.isfinite(row.net_pnl) or not math.isfinite(row.initial_risk_cash) or row.initial_risk_cash <= 0:
            raise ValueError("PnL must be finite and initial risk must be finite and positive")
        if row.exit_time_utc.tzinfo is None or row.exit_time_utc.utcoffset() is None:
            raise ValueError("exit_time_utc must be timezone-aware")
    if not math.isfinite(starting_equity) or starting_equity <= 0:
        raise ValueError("starting_equity must be finite and positive")
    if min_sample < 1:
        raise ValueError("min_sample must be at least 1")

    pnl_values = [row.net_pnl for row in rows]
    r_values = sorted(row.r_multiple for row in rows)
    wins = [value for value in pnl_values if value > 0]
    losses = [value for value in pnl_values if value < 0]
    gross_profit = sum(wins)
    gross_loss = abs(sum(losses))
    profit_factor = gross_profit / gross_loss if gross_loss > 0 else None

    equity = starting_equity
    peak = starting_equity
    max_drawdown = 0.0
    for pnl in pnl_values:
        equity += pnl
        peak = max(peak, equity)
        if peak > 0:
            max_drawdown = max(max_drawdown, (peak - equity) / peak)

    percentile_index = max(0, math.ceil(0.05 * len(r_values)) - 1)
    count = len(rows)
    enough_data = count >= min_sample
    return {
        "strategy_id": rows[0].strategy_id,
        "sample_size": count,
        "status": "INSUFFICIENT_SAMPLE" if not enough_data else "RESEARCH_ONLY_REVIEW_REQUIRED",
        "win_rate": len(wins) / count,
        "expectancy_cash": sum(pnl_values) / count,
        "expectancy_r": sum(r_values) / count,
        "profit_factor": profit_factor,
        "max_realized_drawdown": max_drawdown,
        "p05_r": r_values[percentile_index],
        "gross_profit": gross_profit,
        "gross_loss": gross_loss,
        "net_pnl": sum(pnl_values),
        "starting_equity": starting_equity,
        "ending_realized_equity": starting_equity + sum(pnl_values),
        "auto_promote": False,
        "live_execution_allowed": False,
    }


def compare_strategies(
    trades: Iterable[ClosedTrade],
    *,
    starting_equity: float = 10_000.0,
    min_sample: int = 30,
) -> list[dict]:
    grouped: dict[str, list[ClosedTrade]] = {}
    for trade in trades:
        grouped.setdefault(trade.strategy_id, []).append(trade)
    results = [
        evaluate_strategy(group, starting_equity=starting_equity, min_sample=min_sample)
        for _, group in sorted(grouped.items())
    ]
    return sorted(
        results,
        key=lambda item: (
            item["status"] == "INSUFFICIENT_SAMPLE",
            -item["expectancy_r"],
            item["max_realized_drawdown"],
            item["strategy_id"],
        ),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Offline MGX Strategy Arena (research only)")
    parser.add_argument("csv_path", help="Normalized closed-trade CSV export")
    parser.add_argument("--starting-equity", type=float, default=10_000.0)
    parser.add_argument("--min-sample", type=int, default=30)
    args = parser.parse_args()
    results = compare_strategies(
        load_trades_csv(args.csv_path),
        starting_equity=args.starting_equity,
        min_sample=args.min_sample,
    )
    print(json.dumps(results, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
