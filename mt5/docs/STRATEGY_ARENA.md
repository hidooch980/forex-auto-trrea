# MGX Strategy Arena — Offline research module

## Purpose
Compare strategy candidates from normalized closed-trade CSV exports without connecting to a broker, sending orders, hosting a service or using paid APIs.

## Input schema
CSV header must contain:

```csv
trade_id,strategy_id,exit_time_utc,net_pnl,initial_risk_cash
```

- `trade_id`: stable closed-trade identifier; unique within each strategy.
- `strategy_id`: immutable strategy/version label, e.g. `ema_rsi_v1`.
- `exit_time_utc`: ISO-8601 timestamp with explicit timezone, preferably UTC.
- `net_pnl`: realized PnL after commission, swap and fees, expressed in account currency.
- `initial_risk_cash`: original cash risk at entry, positive and in account currency.

Do not mix account currencies, symbols with incompatible contract conversions, or gross and net PnL in one file. Reconcile partial closes into one normalized trade record before comparison.

## Run locally
From the repository root:

```bash
python mt5/strategy_arena.py path/to/closed_trades.csv --starting-equity 10000 --min-sample 30
```

The output contains sample size, win rate, expectancy in cash and R, profit factor, realized-equity drawdown, fifth-percentile R and net PnL.

## Governance
- A sample below the configured minimum is marked `INSUFFICIENT_SAMPLE`.
- Every result remains `RESEARCH_ONLY_REVIEW_REQUIRED`; no automatic promotion exists.
- The module cannot connect to MetaTrader, modify EA inputs, send orders or enable live trading.
- It does not replace chronological walk-forward, frozen holdout, slippage/latency modeling, multiple-testing correction or independent review.
- Results are only as trustworthy as the supplied closed-trade export and its fee/currency reconciliation.
- This module is not a profitability claim.

For the V4.0 incremental-cost comparison and evidence intake, see
[V4 Crisis Cost Replay](V4_CRISIS_REPLAY.md).
