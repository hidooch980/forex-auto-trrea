# MGX Technical Indicator Contract

## Implemented descriptive calculations

- **ATR:** simple average of the latest N true ranges, not Wilder-smoothed ATR. Output records the period.
- **RSI:** simple average-gain / average-loss oscillator over the latest N close-to-close changes. This is a simple-window RSI, not Wilder-smoothed RSI. Output records the period.
- **Fibonacci retracement:** 23.6%, 38.2%, 50%, 61.8%, 78.6% levels from the latest chronologically valid pair of opposite confirmed pivots. Levels are descriptive and retain swing indices/direction.
- **Cumulative window VWAP:** typical price multiplied by supplied volume, divided by total supplied volume across the exact snapshot window. It is not session VWAP and must not be labelled as such.

## Data quality and fail-closed behavior

- Candles pass the canonical UTC/chronology/OHLCV validation.
- Boolean, non-finite, zero/negative and out-of-range indicator periods are rejected.
- Pivots must be typed, confirmed and within the snapshot.
- Zero or missing volume yields no VWAP value and an explicit `VOLUME_UNAVAILABLE_OR_ZERO` status.
- Insufficient history yields `None` for the unavailable indicator, never a fabricated value.
- Flat swing range yields no Fibonacci levels.
- All numeric outputs are checked for finite values.

## Not implemented by this module

- Wilder-smoothed ATR/RSI, anchored/session VWAP, exchange-grade volume profile, bid/ask delta, footprint, order-flow, Gann, Andrews Pitchfork, or automatic sentiment.
- No indicator is a probability, BUY/SELL signal, entry, stop, target, sizing or permission.
- VWAP/volume calculations are only as trustworthy as the upstream volume semantics and licensed source. Tick volume must not be represented as centralized exchange volume.
