# MGX Technical Hypothesis Generator

## Purpose
`mgx.technical_hypothesis_generator` discovers deterministic confirmed-swing-break research hypotheses from OHLC candle records already persisted and accepted by GFIMAC. It is the first bounded step toward automatic technical hypothesis discovery; it does not claim to be a complete strategy engine.

## Input and evidence contract
- Input is a `PersistedEvidenceSnapshot` with disposition `READY_FOR_ANALYST_ASSEMBLY`.
- GFIMAC fusion must be `VALID`, with no warnings, rejected records or conflicts, and every snapshot record ID must be in the accepted set.
- Each record must match the snapshot symbol, asset class and market scope, use category `ohlc_candles`, contain finite OHLC values, and declare one timeframe in confidence metadata.
- A run accepts one candle per timestamp and one timeframe. Duplicate timestamps or mixed timeframes fail closed rather than silently selecting data.
- Records after the exact snapshot cutoff are rejected.

## Hypothesis rule
- Uses confirmed pivots with configurable positive left/right windows.
- A bullish hypothesis requires a candle close to cross above a previously confirmed swing high; bearish is the inverse below a confirmed swing low.
- The pivot must be confirmed strictly before the break candle. Its origin candle, confirmation candle and break candle record IDs are bound as supporting evidence.
- Output identity is deterministic from instrument, market scope, timeframe, direction, break time and supporting record IDs.

## Output boundary
- Output is a research hypothesis, not a MIEDS Opportunity or BUY/SELL trade instruction.
- No entry map, stop, target, probability, score, position size, risk approval or prop approval is generated.
- Counter-evidence is deliberately left empty and marked for analyst/council completion; the generator does not fabricate a counter-case.
- Human review remains mandatory and `execution_allowed=false`.
- Candidate must still pass analyst counter-evidence, session, MIEDS, GFIMAC, financial research, Account Survival, prop compliance, strategy validation and independent review before even reaching a human-review queue.

## Limitations
- Only confirmed swing breaks are covered; no FVG, Fibonacci, Gann, VWAP, order flow, volume profile, news, fundamentals or multi-timeframe confluence is inferred.
- It does not create its own data feed, scheduler, UI, broker adapter, backtest result or live execution path.
- Source records are only as trustworthy as their registered source contracts and caller-provided health evidence. CI is not live market validation.
