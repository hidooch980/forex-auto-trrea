# MGX Order Block & Trendline Research Module

## Purpose
Offline, provider-neutral market-structure research for the MGX Think Tank. It accepts caller-supplied OHLCV candles and produces explainable candidates, not entries, orders, or financial recommendations.

## Order Blocks
- Bullish candidates require a close above a previously confirmed swing high and bullish displacement; bearish logic is symmetric below a confirmed swing low.
- The zone is the full wick range of the last opposing candle within the configured lookback.
- Output records origin/displacement/swing indices, confirmation index, zone bounds, evidence rule, and lifecycle status.
- A later close through the distal zone edge marks the candidate invalidated; overlap marks it mitigated; otherwise it remains unmitigated.
- OHLC candles cannot prove actual resting institutional orders or identify institutional participants.

## Trendlines
- Support candidates use confirmed pivot lows; resistance candidates use confirmed pivot highs.
- Pivots become confirmed only after the configured right-hand bars have closed. The confirmation index is retained to make look-ahead risk auditable.
- The latest two confirmed pivots define a candidate line. A third/further pivot within declared relative tolerance counts as a touch; three touches are required for the validated-by-third-touch flag.
- A line break is not itself a trade signal. Slope, timeframe, volatility scaling, market regime and sensitivity require out-of-sample evaluation before strategy use.

## Think Tank review contract
Every analysis should carry instrument/venue, timeframe, OHLC source and dataset ID, as-of UTC, candle count, data-quality status, parameter set, algorithm version, candidate IDs, supporting/contradicting evidence and reviewer verdict. Compare OB/trendline confluence with independent structure, liquidity, volatility, session and event context. Do not double-count correlated indicators as independent evidence.

## Guardrails
- Strict increasing UTC timestamps, positive finite prices, internally consistent OHLC and nonnegative volume are required.
- Equal-high/equal-low pivot clusters are skipped to avoid ambiguous pivot selection.
- No feed, broker, account, charting terminal, AI provider or network is connected.
- No live or pending order is generated; output is explicitly marked as not a trade signal.
- Synthetic unit tests validate deterministic logic only, not profitability or market validity.
- Before strategy use: add multi-symbol/timeframe fixtures, gap/session handling, sensitivity analysis, walk-forward and frozen holdout tests, spread/slippage/commission/swap costs and independent review.


## Historical look-ahead control
`detect_order_blocks` accepts an inclusive `as_of_index`. Candidate discovery and mitigation/invalidation lifecycle checks are limited to candles available through that index. The default is the latest available candle. Historical simulations must call the function with the simulated decision-time cutoff; using the full dataset default for earlier decisions is look-ahead leakage. Each result records its cutoff index and timestamp. This reduces one known leakage path but does not certify the full backtest as look-ahead-free.
