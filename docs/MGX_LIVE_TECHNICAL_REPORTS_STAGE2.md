# MGX Local Live Technical Reports — Stage 2

## Scope
mgx/live_technical_reports.py converts caller-supplied, validated, closed OHLC candles into a deterministic point-in-time technical report. It reuses the canonical chart geometry engine and reports freshness, confirmed pivots, trendline candidates and horizontal support/resistance candidates.

## Safety
- The caller must set closed_candles_only=true; otherwise the report is rejected.
- Timestamps must be timezone-aware; OHLC chronology and invariants are checked.
- Unknown fields, including account or identity fields, are rejected.
- Stale or future candle data fails closed.
- The report always sets trade_signal=NO_TRADE, execution_allowed=false and is_trade_signal=false.
- VALID means only that the supplied last candle is within the configured age limit; it does not prove a live feed or broker provenance.

## Integration boundary
This module does not make the MT5 quote collector produce OHLC bars. A separate reviewed local MT5 closed-bar export and ingestion path is still required before reports can refresh continuously from the terminal. No quote is converted into a fabricated candle.

## Test
python -m unittest mgx.tests.test_live_technical_reports
