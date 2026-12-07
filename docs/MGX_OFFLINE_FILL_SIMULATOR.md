# MGX Offline Fill Simulator

## Purpose

`mgx.offline_fill_simulator` turns a single analyst-authored market-entry
trade plan and a caller-supplied historical bid/ask OHLC dataset into a
`StrategyTradeResult` compatible with the existing walk-forward validator.

## Model rules

- Only quote bars that start at or after the signal timestamp may be used.
- All bars must be chronological, non-overlapping, same-instrument and from one
  dataset revision with a SHA-256 manifest hash.
- Both bid and ask OHLC are required. Spread is calculated from bid/ask quotes.
- Entry is at the first eligible bar open, with explicit per-side slippage and
  market-impact offsets.
- Stop gaps fill at the worse bar open. Target gaps receive no price improvement.
- If stop and target are both touched in one OHLC bar, the stop is assumed first.
- If neither is touched within the maximum holding bars, the trade exits at the
  last bar close.
- Commission, spread, slippage, impact, swap and funding are accounted for
  separately in the resulting strategy trade record.
- Swap and funding are linear elapsed-day charges. Broker rollover schedules,
  triple-swap calendars and account-specific financing rules are not modeled.

## Explicit non-modelled effects

This is not a tick-level or broker execution simulator. It does not model
partial fills, order-book depth, queue priority, latency, re-quotes, broker
rejections, dynamic market impact, liquidity constraints, exchange matching,
or intrabar price path. OHLC ambiguity is resolved stop-first and reported.

## Safety and use

The output is simulated historical research data, not a prediction or evidence
of live execution quality. It can be passed into the existing strategy
walk-forward and frozen-holdout validator only with the same dataset manifest,
source IDs and evidence IDs. It never submits orders and always requires human
approval; `execution_allowed=false`.
