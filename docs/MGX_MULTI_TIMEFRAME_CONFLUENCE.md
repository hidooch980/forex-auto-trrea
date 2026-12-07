# MGX Multi-Timeframe Confluence

- Accepts at least two separately persisted OHLC snapshots for one exact symbol, asset class and market scope.
- Every timeframe must use the exact same UTC as-of cutoff.
- Timeframe is read from the validated persisted candle metadata; caller cannot override it.
- Each timeframe independently passes the canonical clean GFIMAC evidence gate and technical board validation.
- Support/resistance candidates are clustered by explicit relative-price tolerance. A confluence group must contain at least two distinct timeframes.
- Each cluster preserves its timeframe labels and source record IDs.
- Missing or blocked timeframe evidence fails the requested multi-timeframe brief closed; it is not silently omitted.
- This module does not infer a directional trade, probability, entry, stop, target or order permission.
- It does not align different candle frequencies by resampling; each supplied snapshot must already represent its declared timeframe.
