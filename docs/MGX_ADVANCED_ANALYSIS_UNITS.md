# MGX Advanced Analysis Units — Phase 1

## Design principle
The Think Tank is strengthened by independent, measurable analytical units rather than a larger count of nominal agents. Each unit emits metrics, evidence labels, status and limitations. No unit emits an order instruction or probability of profit.

## Units delivered
1. **Volatility** — true-range ATR and ATR/price ratio. No universal threshold is hard-coded.
2. **Market regime** — close-path efficiency ratio and net direction over a declared window. Descriptive only, not a forecast.
3. **Volume participation** — latest volume versus prior median. A zero baseline yields undefined ratio, never division by zero. OTC FX volume may be tick volume, not consolidated volume.
4. **Liquidity sweep candidate** — latest candle wicks beyond prior lookback high/low and closes back inside. This is a price pattern, not proof of actual resting orders or stop fills.
5. **Structure break candidate** — close relative to latest confirmed swing high/low. CHOCH is deliberately not asserted without prior trend context.
6. **Multi-timeframe agreement** — compares direction classifications across at least two caller-supplied timeframes and reports aligned/conflicted/mixed. It does not resample or pretend timestamps align.

## Integration contract
- Inputs are supplied OHLCV candles; no feed, broker, account, chart terminal or API is connected.
- Every run must preserve instrument, venue, timeframe, source/dataset ID, as-of UTC, candle count, data-quality result, parameter set, algorithm version and run ID at the calling boundary.
- Keep each unit's output independent. Do not treat correlated measures (e.g. trend direction, structure break and trendline slope) as independent votes.
- The independent critic must inspect missing data, look-ahead, regime changes, parameter sensitivity and contradictory evidence.
- The final judge may return INSUFFICIENT_EVIDENCE or NO_TRADE. A majority vote cannot override missing or poor-quality data.
- No confidence percentage is generated until calibration on out-of-sample forecasts has been demonstrated.

## Next validation gates
Multi-symbol/timeframe fixtures; gap and session handling; tick-volume provenance; DST/session calendar correctness; sensitivity tests; walk-forward and frozen holdout evaluation; execution costs; independent review; comparison with simple baselines. Synthetic fixtures validate code contracts only, not edge or profitability.

## Safety
All outputs are research-only. This package does not connect to a provider, broker or account and cannot place, modify or close an order.
