# MGX Candle Data Quality Diagnostics

## Purpose
Detect input-quality risks before market-structure and analytical-unit outputs are considered. Diagnostics are explicit and non-destructive: no row is dropped, interpolated, rewritten or silently repaired.

## Checks
- UTC timestamp validation and strictly increasing time inherited from the market-structure validator.
- Expected bar cadence, configurable tolerance, irregular/short intervals, long gaps and estimated missing-bar count.
- Median high-low range and robust configurable range-outlier flags.
- Zero-volume count and fraction, with volume semantics caveat.
- Explicit `data_modified=false` and review status.

## Critical interpretation
- The caller must provide the correct expected interval for the selected timeframe.
- Forex weekends, market holidays, exchange sessions, maintenance windows and DST can create legitimate gaps. The diagnostic flags cadence differences; it cannot know the venue calendar without an independently supplied calendar.
- Range outliers are review flags, not proof of bad data. News shocks and legitimate volatility can create large candles.
- Zero volume may mean unavailable volume, feed behavior or a quiet market; it is not automatically a bad candle.
- A clean result means only that these configured checks found no anomaly. It is not a general certification of source accuracy, completeness or authenticity.

## Integration gate
Before a strategy consumes OHLCV, persist source ID, dataset ID, venue, instrument, timeframe, collection timestamp, expected interval, session-calendar version, diagnostic parameters and result. If status is `review_required`, the analysis pipeline should quarantine the run for human review rather than silently proceeding.

Synthetic tests validate the diagnostic contract only; no live feed is connected.
