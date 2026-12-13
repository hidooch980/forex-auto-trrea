# MGX Advanced Chart Geometry Engine
## Architecture and implementation contract — v1

Status: implementation baseline / research-only. This document does not certify production readiness.

### Mission and boundaries
A deterministic, point-in-time geometry research service shared by OMNIBRAIN and relevant strategy desks. It detects and validates chart geometry, records provenance and uncertainty, and supplies descriptive evidence to strategy evaluation. It does not place orders, issue BUY/SELL instructions, bypass portfolio risk, or claim predictive certainty.

### Integration
Market data + canonical instrument registry -> data quality/timeframe normalization -> geometry primitives -> multi-timeframe evidence join -> strategy-specific geometry profile -> OMNIBRAIN debate/synthesis -> portfolio risk and independent D12 veto -> human review. Geometry findings alone never authorize execution.

### Canonical line contract
Each line has stable line_id, line_type, symbol, venue/provider context, timeframe, start/end timestamps, anchor coordinates, creation/update timestamps, source (MANUAL/AUTOMATIC), lifecycle status, score and score-state, evidence references, algorithm/version, dataset hash, as-of timestamp/index, validation history and limitations. A line is point-in-time immutable: lifecycle changes append validation events; do not rewrite historical knowledge. Manual and locked lines are preserved during automatic refresh.

### Detection and anti-look-ahead
Pivots become available only after the configured right-side confirmation bars have closed. Every historical query requires an as-of index/time; candidates and lifecycle classification must use only data available at that cutoff. Incomplete candles are excluded. Never backfill a signal into a time before its confirmation. Repainting tests compare previously emitted point-in-time results with later runs.

### Scoring
Weights (maximum 100): touches 15; freshness 10; reaction 15; multi-timeframe 15; liquidity confluence 15; volume confirmation 10; market-structure confirmation 10; historical out-of-sample validity 10. Every component is normalized 0..1. Missing evidence yields INSUFFICIENT_DATA rather than silently imputing zero. Explicit penalties cover deep penetrations, invalid/repeated touches and stale evidence. Score is a research quality index, not trade probability.

### Breakout lifecycle
Classify wick-only, candle-close, momentum, volume-confirmed, retest pending/confirmed, failed breakout and reversal. ATR, volume semantics, spread, costs, higher timeframe and structure must be supplied by their respective services. A breakout classification is never a trade signal. The v1 primitive distinguishes wick, close, momentum and volume states; retest/reversal lifecycle remains a follow-on.

### Strategy routing
Profiles are defined for scalping, day, swing, position, smart-money, order-flow, breakout, reversal, trend-following, mean-reversion, momentum and quantitative strategies. Profiles are routing allow-lists, not proof that every listed detector is implemented.

### Tool-family implementation register
| Family | Scope | v1 status |
|---|---|---|
| Trendlines | pivots, support/resistance trendline candidates | Partial primitive implemented |
| Support/resistance | horizontal pivot clusters | Partial primitive implemented |
| Fibonacci | confirmed-pivot retracement and extension levels | Partial implementation added; fan/arc/time zones/clusters not implemented |
| Andrews pitchfork | classic/Schiff variants and parallels | Not implemented |
| Channels | parallel/regression/Donchian/Keltner/adaptive | Not implemented |
| Gann | fan/grid/square/box/time cycles | Not implemented; requires explicit price-time scale calibration |
| Statistical | regression, standard error/deviation, ATR bands | Not implemented |
| Moving averages/VWAP | SMA/EMA/WMA/HMA/VWMA/VWAP anchors | Not implemented |
| Liquidity | equal highs/lows, pools, sweeps, protected swings | Existing market-structure work only; integration pending |
| Smart Money | BOS/CHoCH/MSS, OB, breaker, mitigation, FVG | Existing candidates exist; point-in-time audit/integration pending |
| Volume geometry | POC/VAH/VAL/HVN/LVN and profiles | Not implemented; FX volume must retain provider/tick semantics |
| Time geometry | sessions, separators, opens/closes, event markers | Not implemented |

### Data semantics
All timestamps are UTC and source timestamps are preserved. FX tick volume is provider-specific activity data, not consolidated centralized market volume. VWAP and volume profile must state their input volume source and venue. Gann angles are not meaningful without a declared price-per-time scale; chart zoom pixels must never be treated as market geometry. Cross-provider symbol mapping and contract/session calendars must be explicit.

### UI contract
The future chart adapter consumes versioned geometry DTOs and supports group visibility, style, timeframe, score/state, ID/source/created-at, manual lock, valid/broken filters, confluence overlays, per-line evidence, density limits and stale-data warnings. No renderer is included in this Python research module.

### Audit, performance and persistence
Persist dataset hash, source IDs, algorithm version, as-of timestamp, deterministic line ID, validation event and decision run ID. Incremental updates/cache invalidation must be keyed by symbol+venue+timeframe+algorithm version+last closed bar. Restore must be deterministic. Do not treat a local hash chain as protection against privileged filesystem replacement.

### Mandatory validation
Unit tests for each detector; integration and multi-timeframe alignment; strict no-look-ahead and incomplete-candle tests; historical replay; walk-forward and frozen out-of-sample evaluation; performance and memory bounds; duplicate merge; malformed/missing data; repainting; deterministic regression snapshots. CI source tests do not equal broker feed, terminal, or chart UI validation.

### Release gates
1. Tool-family inventory has implemented/unsupported status with evidence.
2. All supported algorithms have unit/integration/replay tests.
3. No-look-ahead and no-repaint gates pass.
4. Strategy routing and risk handoff are wired and tested.
5. Chart UI manual/automatic/hybrid behavior is tested; manual geometry cannot be silently deleted.
6. Independent D12 review and human approval boundary are verified.
7. Documentation, benchmark results, performance and limitations are published.
8. Only then may a human owner consider moving beyond research/shadow status.

### Current explicit limitations
This v1 baseline implements validation, confirmed pivots, trendline candidates, horizontal pivot clustering, score completeness and initial breakout classification. It does not implement all drawing families, UI rendering, live feed, all-strategy call-site wiring, full multi-timeframe confluence, complete retest/failure lifecycle, broker execution, or production certification.


## Follow-up hardening — volume provenance and malformed geometry

- Volume-confirmed breakout classification now requires the candle's volume semantics and the supplied baseline semantics to match explicitly. Unknown, omitted or mismatched semantics cannot upgrade a momentum break to a volume-confirmed break.
- Non-finite line equations and invalid volume baselines are rejected before classification.
- Horizontal-zone clustering validates externally supplied pivot type, kind, indices, positive finite price and UTC timestamp before sorting or grouping.
- Regression tests cover matching/missing/mismatched volume semantics and malformed line, baseline and pivot inputs.

This strengthens the existing research primitive only. It does not implement a chart renderer, full Fibonacci/channel/order-block/volume-profile detector family, broker feed, or execution path. Missing tool families remain explicitly unavailable rather than being represented as completed detections.


### Breakout lifecycle follow-up

- Added point-in-time close-break lifecycle classification with explicit `RETEST_PENDING`, `RETEST_CONFIRMED`, `RETEST_EXPIRED` and `FAILED_BREAKOUT` outcomes.
- The classifier only evaluates candles through the requested closed-bar cutoff, requires a close back across the line to mark failure, and requires a later wick touch with a close retained on the breakout side to confirm a retest.
- This is descriptive research evidence only. It does not create an entry, stop, target, probability or execution permission.


### Geometry report integration

- `build_geometry_report` now selects the latest confirmed alternating pivot pair available at the requested as-of cutoff and includes its Fibonacci retracement/extension overlays in the report. If no valid pair exists, the report returns no Fibonacci levels rather than synthesizing anchors.


### MGX technical-adapter wiring

- The canonical technical capability adapter now includes a chart-geometry report in its market-structure evidence digest when (and only when) the operator supplies an explicit timeframe in `MarketResearchContext.timeframe`.
- The report symbol is bound to the research request instrument ID; the timeframe is never inferred from candle spacing or broker defaults.
- If timeframe is absent, geometry is explicitly marked unavailable in the evidence digest and the adapter records `chart_geometry_unavailable:explicit_timeframe_required`; the rest of the validated technical research may continue.
- Geometry output is checked for descriptive-only semantics and valid data quality. It cannot authorize trades or create a trade signal.
- Adapter tests cover absent, blank and explicit timeframe behavior, including symbol/timeframe binding.


### Confirmed BOS / CHoCH events

- The market-structure engine now emits close-confirmed BOS/CHoCH research events from previously confirmed swing pivots.
- The first directional break bootstraps the observed structure direction as BOS; a subsequent break against that direction is CHoCH; a same-direction break remains BOS.
- Each event records its pivot confirmation index, break index, broken level and point-in-time cutoff. Only bars through the inclusive cutoff are considered.
- An ambiguous candle crossing both the latest confirmed high and low levels is ignored rather than guessed. Outputs are explicitly non-trade-signals.
- MSS is not aliased to CHoCH: it remains a separately specified/unsupported family until its displacement and confirmation semantics are independently defined and tested.
