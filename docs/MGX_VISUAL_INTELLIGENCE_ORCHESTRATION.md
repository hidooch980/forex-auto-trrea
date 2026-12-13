# MGX Visual Intelligence & Engine Orchestration

Status: PROPOSED DESIGN — documentation only; no renderer or dashboard feature is claimed implemented.
Scope: one canonical MGX Core, offline/research-first, source-bound visual evidence. This proposal does not enable trading.

## 1. Product objective

Turn MGX from a set of analysis outputs into an explainable visual research workspace. Every visual must answer:
- What was observed, on which symbol/timeframe, and as of what UTC cutoff?
- Which source records and engines support the observation?
- Which engines disagree or lack data?
- What would invalidate the hypothesis?
- Why did the council return WAIT / NO_TRADE / HUMAN_REVIEW?

Charts are evidence views, not decorative overlays. A chart annotation must be traceable to an immutable evidence/decision record. Missing or stale data is shown as missing/stale, never interpolated into a fabricated quote.

## 2. Chart workspace — proposed views

### A. Multi-timeframe master chart
- Candlesticks with selectable M5/M15/M30/H1/H4/D1/W1 panes.
- Synchronized crosshair and UTC time cursor; show broker/server time separately only when verified offset evidence exists.
- Higher-timeframe levels projected onto lower timeframes with source timeframe and source record ID.
- Confluence zones shown as ranges, not falsely precise single-price lines.
- Toggle for raw price, normalized price, volume type and data-quality overlay.
- Bar-close marker and as-of cutoff; no future candles in historical replay.

### B. Structure and geometry layer
- Confirmed swing highs/lows with confirmation timestamp distinct from pivot timestamp.
- Automatic/manual trendlines, channels, support/resistance, horizontal levels and line lifecycle (active/broken/invalid/expired).
- Breakout states: wick-only, candle-close, momentum/volume-confirmed, retest pending, failed breakout.
- Pullback versus retest as separate labels; first revisit and broader retracement must not be conflated.
- Range boxes with boundaries, touches, width/ATR ratio, age and invalidation.
- Order blocks, fair-value gaps and liquidity pools only when the corresponding detector has validated source bars; show lifecycle and mitigation.
- Candlestick pattern markers with exact candle and detector version.
- Every overlay has confidence *state* and evidence; never display an uncalibrated score as probability.

### C. Indicator and volatility panel
- RSI, MACD, ATR, ADX, moving averages and Bollinger bands with parameter/version disclosure.
- Volatility regime and market regime ribbon.
- Divergence markers only after both pivots are confirmed; repainting status visible.
- Indicator thresholds configurable per profile, but defaults versioned and immutable in historical replay.

### D. Volume, liquidity and session panel
- Distinguish broker tick volume, exchange volume and unavailable volume; never label tick volume as centralized FX volume.
- Session boxes (Asia/London/New York) only with verified timezone/DST calendar.
- Spread, slippage and depth only when a real broker snapshot provides them; otherwise panel says NOT_AVAILABLE.
- Economic event markers use published time, source, impact and revision timestamp.

### E. Cross-asset / macro dashboard
- Currency-strength matrix built from source-backed pairs and an explicit formula/window.
- Correlation and rolling beta panels with observation count and regime caveat.
- Yield/rates, inflation, employment, COT and risk sentiment only where dated primary-source observations exist.
- Highlight contradictory macro/technical evidence rather than blending it into a single opaque score.

### F. Replay and comparison
- Point-in-time replay with a hard as-of cutoff and deterministic event timeline.
- Compare two strategy/parameter versions on the same historical dataset hash.
- Overlay backtest fills only from actual simulator output; separate simulated from broker-reported execution.
- Export chart snapshot plus sidecar JSON evidence manifest and hashes.

## 3. Flowcharts — proposed interactive diagrams

### A. End-to-end decision lineage
```mermaid
flowchart TD
  A[Source snapshots] --> B[Identity and freshness checks]
  B --> C{Data quality PASS?}
  C -- No --> W[WAIT / NO_TRADE]
  C -- Yes --> D[Technical and chart geometry]
  C -- Yes --> E[Fundamental and news analysis]
  C -- Yes --> F[Regime and cross-asset context]
  D --> G[Evidence ledger]
  E --> G
  F --> G
  G --> H[Specialist council]
  H --> I[Independent skeptic and invalidations]
  I --> J[Risk and prop constraints]
  J --> K{All gates clear?}
  K -- No --> W
  K -- Yes --> L[Human review packet]
  L --> M[Owner decision recorded]
  M --> N[Research outcome only]
```
The terminal node deliberately stops at recorded research/owner decision in this phase. It is not an order route.

### B. Chart hypothesis lifecycle
```mermaid
stateDiagram-v2
  [*] --> Candidate
  Candidate --> Confirmed: closed bars satisfy rule
  Candidate --> Rejected: invalid structure
  Confirmed --> RetestPending: level revisited
  RetestPending --> Held: close respects level
  RetestPending --> Failed: close invalidates level
  Held --> Expired: age or regime invalidation
  Failed --> [*]
  Rejected --> [*]
  Expired --> [*]
```

### C. Engine dependency and veto map
```mermaid
flowchart LR
  Q[Data quality] --> T[Technical engines]
  Q --> F[Fundamental/news]
  Q --> R[Regime/cross-asset]
  T --> C[Council]
  F --> C
  R --> C
  C --> S[Skeptic]
  S --> G[Risk gate]
  G --> H[Human review]
  V[Independent risk veto] -. blocks .-> G
  P[Prop rule gate] -. blocks .-> G
  I[Identity/provenance] -. blocks .-> Q
```

### D. Failure and recovery flow
```mermaid
flowchart TD
  A[Engine execution] --> B{Timeout / malformed / stale?}
  B -- No --> C[Validate typed result]
  B -- Yes --> D[Quarantine engine result]
  C --> E{Schema and provenance valid?}
  E -- Yes --> F[Append evidence]
  E -- No --> D
  D --> G[Record reason and affected dependencies]
  G --> H[Recompute dependent views as incomplete]
  H --> I[WAIT / NO_TRADE]
  F --> J[Continue council]
```

## 4. Visual orchestration and usability features

1. **Engine dependency graph:** click an engine to see inputs, outputs, upstream/downstream dependencies, version, status and last verified test evidence.
2. **Evidence-to-chart linking:** selecting a council statement highlights the exact candles/levels/news events it references.
3. **Contradiction heatmap:** matrix of bullish/bearish/neutral/unknown outputs by engine and timeframe; no forced consensus.
4. **Confidence decomposition:** show component evidence (touches, freshness, MTF alignment, volume quality, invalidation penalties) separately. Never manufacture probability calibration.
5. **Data lineage explorer:** source → dataset → normalized records → engine → evidence packet → council → decision.
6. **Scenario tree:** base/upside/downside/stress paths with assumptions, historical sample count and Monte Carlo limitations; scenarios are not forecasts.
7. **Risk waterfall:** account daily loss, max drawdown, correlated exposure, currency concentration, event risk, prop limits; show which gate vetoed and by how much.
8. **Decision timeline:** immutable append-only events for analysis, revisions, invalidations, human review and owner action.
9. **Engine health board:** NOT_IMPLEMENTED / SOURCE_IMPLEMENTED / CI_BUILT / CI_TESTED / DEVICE_TESTED / BLOCKED; last CI SHA and last test time.
10. **Accessibility and performance:** dark/light, keyboard navigation, Persian/English labels, high-contrast mode, lazy-load overlays, downsampled display data with exact raw-data link.

## 5. Proposed visual contract

Introduce a renderer-neutral view model, separate from domain calculations:

- `ChartViewSpec`: symbol, timeframe, dataset_id/hash, as_of_utc, display_timezone, candle series reference, overlay references, panel specs, viewport.
- `ChartOverlay`: overlay_id, type, geometry, status, source_engine, engine_version, evidence_ids, created_at, confirmed_at, invalidation, confidence_state, style_key.
- `FlowGraphSpec`: graph_id, version, nodes, edges, layout_hint, as_of_utc.
- `FlowNode`: node_id, type, label_key, status, input_refs, output_refs, gate_reason, duration_ms.
- `FlowEdge`: from, to, relation, condition, evidence_ids.
- `EvidenceLink`: evidence_id, source_id, dataset_hash, candle/time range, engine/version, quality status.
- `VisualSnapshotManifest`: snapshot_id, view spec hash, data hashes, engine versions, locale, renderer version.

Rules:
- No executable expressions in graph payloads.
- No arbitrary HTML or script from evidence sources.
- Strict schema/version validation, size limits and allowlisted overlay types.
- Unknown engine state renders as UNKNOWN, never PASS.
- All timestamps UTC internally; display timezone is presentation-only.
- Renderer cannot change domain decisions or invoke broker actions.

## 6. Proposed implementation order and acceptance gates

| Phase | Deliverable | Acceptance |
|---|---|---|
| V1 | Renderer-neutral chart/flow contracts | Strict schema, hash, version and size-limit tests |
| V2 | Static chart overlays for existing geometry | Golden fixtures, exact evidence links, no-lookahead tests |
| V3 | Multi-timeframe synchronized view | Mixed cutoff, symbol and broker identity rejection tests |
| V4 | Decision flow and engine dependency graph | Every edge maps to declared capability; cycles and missing nodes handled |
| V5 | Replay, contradiction heatmap and risk waterfall | Deterministic replay; veto reason visible; no hidden score |
| V6 | Dashboard integration | Auth/role/CSRF, XSS-safe rendering, pagination and performance tests |
| V7 | Device validation | Windows desktop + Android companion tests on actual devices |

## 7. Priority upgrades to existing engines

- **Chart geometry:** line lifecycle, channels, confluence zones, confidence decomposition and invalidation history.
- **Breakout/pullback:** distinguish wick, close, impulse, first retest, deep pullback, failed breakout and expiry; all point-in-time.
- **Market regime:** trend strength, volatility percentile, transition persistence and regime uncertainty; do not present heuristic labels as probabilities.
- **Multi-timeframe:** distinguish structural confluence from candlestick-pattern alignment; require common cutoff and verified identity scope.
- **Candlesticks:** pattern context by volatility/session/regime, duplicate suppression and post-pattern outcome study.
- **Technical indicators:** parameter registry, warm-up validity, normalization and cross-timeframe alignment.
- **News/macro:** event timeline, currency impact map, revisions, source hierarchy and pre/post-event windows.
- **Risk/prop:** visual risk waterfall, correlated exposure map, daily/max loss trajectory and independent veto path.
- **Monte Carlo:** regime-conditioned and block-bootstrap research only after serial-dependence tests; portfolio covariance and costs explicit.
- **Skeptic:** counter-hypothesis panel, invalidation level, missing evidence and strongest opposing explanation.

## 8. Security, truthfulness and operational boundaries

- Visual layer is read-only and has no order API.
- No live data is shown unless a source is connected, authenticated, fresh and provenance-verified.
- Backtests, simulated fills, imported snapshots and broker-reported data use different visual badges and legends.
- A green chart overlay means its detector rule passed, not that a trade is approved.
- WAIT / NO_TRADE must remain first-class outputs.
- No auto-trading activation, release, external service, paid provider, or merge is part of this proposal.
- PR #245 remains Draft/open/unmerged until explicit owner approval.

## 9. Definition of done

A visual feature is complete only when: domain contract is versioned; source/evidence references are preserved; point-in-time/no-lookahead tests pass; malformed/stale/conflicted data tests pass; renderer escapes untrusted labels; accessibility/performance tests pass; and the view is validated on supported desktop/mobile devices. A diagram in documentation alone is not implementation.
