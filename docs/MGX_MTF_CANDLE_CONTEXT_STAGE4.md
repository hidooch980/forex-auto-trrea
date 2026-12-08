# MGX multi-timeframe candle context — Stage 4

## Purpose
Aggregate the already-built, closed-candle reports by symbol and timeframe. The output describes whether candle-pattern directions agree, conflict, or are missing. It is not a trend engine, a probability model, or a trading signal.

## Rules
- Only reports with `data_quality=VALID` contribute directional evidence.
- Stale or unknown-quality timeframes suppress any alignment claim and produce `INCOMPLETE_STALE_DATA_WAIT`.
- Bullish and bearish pattern evidence in one timeframe is an explicit intra-timeframe conflict.
- Bullish and bearish evidence across timeframes is an explicit cross-timeframe conflict.
- Multiple patterns within one timeframe do not count as multiple independent timeframe votes; the aggregator counts timeframe states.
- Neutral and context-required patterns do not create directional evidence.
- Missing timeframes are not synthesized.
- Every output has `probability=null`, `trade_signal=NO_TRADE` and `execution_allowed=false`.
- Scope is strictly `CANDLE_PATTERN_DIRECTION_ONLY_NOT_TREND_CONFLUENCE`. Trend, support/resistance, volume quality, news, risk and account constraints are not inferred by this aggregator.

## Report output
The local CLI `python -m mgx.mt5_ohlc_report_cli` now adds `multi_timeframe_candle_context` beside each per-timeframe report. It reads only the local closed-OHLC CSV and writes the JSON report bundle atomically.

## Acceptance boundaries
Python tests validate deterministic aggregation and conflict/stale handling. Actual cross-timeframe correctness still requires real MT5 demo exports, correct broker UTC offsets, chart Data Window comparison and historical/out-of-sample review. The feature remains research-only.
