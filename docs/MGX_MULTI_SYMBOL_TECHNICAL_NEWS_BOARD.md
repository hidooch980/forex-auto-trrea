# MGX Multi-Symbol Technical & News Board

**Module:** `mgx/market_intelligence_board.py`  
**Status:** source implementation candidate; CI and runtime verification pending  
**Execution posture:** research and human review only

## Purpose

Provide one point-in-time board over an explicitly supplied instrument universe. For each symbol, the board reports confirmed swing-derived support/resistance levels, candidate trendlines, last available close, and source-bound news/economic-event metadata.

This is not a claim that MGX currently knows every tradable instrument. Universe coverage is exactly the symbols supplied by the caller and backed by persisted records.

## Inputs and evidence gates

- One clean `PersistedEvidenceSnapshot` per symbol for `ohlc_candles`.
- Optional matching news snapshot at the exact same UTC cutoff for `news_event` and `economic_event`. The offline `mgx/economic_calendar.py` evaluator can provide explicit currency-matched event-risk windows; callers must preserve its provenance and WAIT dispositions.
- Snapshots must already have passed the canonical store-owned source registry, point-in-time source-health and GFIMAC fusion gates.
- All records must be accepted, without warnings, rejected records or unresolved conflicts.
- All symbols in one board must share the same as-of cutoff.
- OHLC series must have one timeframe, unique strictly ordered timestamps, valid finite prices and no future records.

## Technical outputs

- Confirmed pivot-derived support and resistance levels.
- Distance from the latest persisted close, as a descriptive ranking field.
- Trendline candidates anchored to confirmed pivots, with touch count and third-touch validation metadata.
- Every level retains the source record ID and pivot/confirmation timestamps.
- No Fibonacci, Gann, Andrews Pitchfork, VWAP, Volume Profile, order-flow or SMC claims are implied by this module.

## News and event outputs

- News records are source-bound persisted DataRecords.
- Required metadata: publisher ID, headline, event type, impact class and publication timestamp.
- Publication timestamp must equal the record event timestamp; future records are rejected.
- Impact scale is LOW / MEDIUM / HIGH / CRITICAL.
- Affected-symbol mapping must explicitly include the requested symbol.
- The board does not infer bullish/bearish sentiment, causal price impact, truth of the headline beyond the upstream source contract, or a probability of market movement.
- Missing news is reported as NEWS_UNAVAILABLE or NO_MATCHING_NEWS, never as “no news risk”.

## Multi-symbol coverage and failure policy

- Caller-declared universe only; no automatic exchange/broker symbol discovery.
- Duplicate symbol/scope snapshots and mixed as-of cutoffs are rejected.
- A symbol-specific invalid snapshot is reported BLOCKED while other valid symbols remain visible.
- Missing news does not invalidate technical levels; it is visibly marked unavailable.
- The board is an analysis summary, not a MIEDS opportunity, entry map, target, risk approval or trade signal.

## Explicit non-capabilities

The board itself has no provider network clients, credentials, continuous scheduler, real-time news feed, automatic economic-calendar feed, broker/terminal integration, chart UI, notifications, sentiment model, automatic universe discovery, backtest claim or execution route. The separate economic-calendar module supports operator-supplied offline CSV only; live feed integration is not claimed.

## Acceptance checks

- Confirmed levels are traceable to persisted record IDs.
- News is bound to the exact symbol, market scope and UTC cutoff.
- Future, stale/unverified, conflicting, warned or rejected evidence cannot be promoted by this module.
- Incomplete symbol coverage is measurable through requested/analyzed/blocked counts.
- `human_review_required=true` and `execution_allowed=false` remain invariant.
