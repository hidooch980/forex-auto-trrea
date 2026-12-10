# MGX Function-Level Duplicate and Ownership Audit

**Audit base:** `main`  
**Base SHA:** `2d110531b7e86c02d0b372c0857632b3c213801c`  
**Scope:** source-level function and responsibility review; no production code changed and no files deleted.

## Executive result

This audit distinguishes:
- **Confirmed duplicated logic:** the same computational responsibility is implemented in more than one module.
- **Overlapping but distinct responsibilities:** adjacent stages that should share contracts, not be collapsed blindly.
- **Complementary components:** similar names but different lifecycle or operational purpose.

No claim is made that every semantic duplicate in the repository has been found. The findings below are limited to the inspected files and exact base SHA.

## 1. Confirmed duplicated logic: candle validation and confirmed pivots

### Implementations

- `mgx/chart_geometry.py`
  - `validate_candles(GeometryCandle)`
  - `confirmed_pivots(..., as_of_index=...)`
- `mgx/market_structure.py`
  - `validate_candles(Candle)`
  - `confirmed_pivots(Candle)`

Both modules independently validate chronological OHLC candles and calculate unique high/low pivots with left/right confirmation windows. This is duplicated computational responsibility, not byte-identical code.

### Material differences that prevent safe deletion

- Geometry uses `GeometryCandle` / `PivotPoint`; market structure uses `Candle` / `Pivot`.
- Geometry supports explicit `as_of_index` and validates the cutoff; market-structure pivots operate on the full supplied iterable. Its OB detector first slices the input to the requested cutoff.
- Validation rules and exception types/messages differ.
- Geometry carries timestamp and volume-kind metadata in its candle model; market structure has a simpler candle model.
- The output schemas and pivot-kind casing differ.

### Current consumer path

`mgx/market_intelligence_board.py` imports `Candle`, `validate_candles`, `confirmed_pivots` and `detect_trendlines` from `mgx.market_structure`. Geometry is a separate capability path.

### Recommended ownership

Make one canonical pivot/market-structure calculation contract inside MGX, with explicit point-in-time cutoff semantics. Preserve compatibility adapters for both existing candle schemas until every caller and test is migrated. Do not remove either public API in this audit step.

The existing PR #237 parity tests are relevant evidence and should remain part of the migration gate. Required acceptance tests: same OHLC input converted to either schema must produce equivalent pivot indices, confirmation indices, kinds and prices; cutoff tests must prove no future-bar leakage; tie-extrema and invalid-input behavior must be explicit.

## 2. Chart geometry versus market structure: adjacent, not wholly duplicate

- `chart_geometry.py`: trendline candidates, horizontal zones, line scoring, line-break classification and geometry reports.
- `market_structure.py`: order-block candidates and trendline detection, in addition to pivots.

The trendline responsibilities overlap. The geometry engine has richer line lifecycle and evidence scoring; market structure is also the current dependency of the market-intelligence board.

**Recommendation:** designate chart geometry as the canonical owner of line geometry and lifecycle only after parity tests cover current `detect_trendlines` consumers. Keep order-block/BOS/CHoCH logic in the market-structure domain. Route board outputs through the canonical geometry contract rather than maintaining a second line algorithm.

## 3. Market board pipeline: complementary layers, not duplicates

- `market_board_service.py::build_persisted_market_board` is an adapter from the canonical persisted store and freshness policies.
- `market_intelligence_board.py::build_market_board` and `analyze_symbol_snapshots` perform analysis over already-built persisted evidence snapshots.
- `market_halls.py::route_research_job` defines a deterministic research routing contract; its own module docstring explicitly says no broker, worker fleet, feed or live venue is connected.

**Recommendation:** keep one board-analysis implementation. Keep the service as the sole persisted-store intake adapter. Treat market halls as orchestration policy only until a real dispatcher exists; do not describe routing contracts as a deployed queue or runtime.

## 4. Currency exposure: policy and measurement are different responsibilities

- `portfolio_currency_exposure.py::calculate_portfolio_currency_exposure` calculates portfolio-level currency exposure from positions.
- `currency_exposure_risk.py::evaluate_currency_exposure_policy` evaluates measurements against configured policy limits.

These should be connected by a typed contract, not merged into one module. The calculation layer must not silently apply policy; the policy layer must not recalculate position exposure independently.

**Recommendation:** one measurement producer, one policy evaluator, one canonical result schema. Add contract tests for currency normalization, sign conventions, stale marks and missing conversion evidence before any refactor.

## 5. Account survival and portfolio risk: distinct scopes

- `account_survival.py` owns account profiles, prop rule sets, account twins, sizing and trade-permission gateway.
- Currency exposure modules own portfolio currency concentration and its policy.

These are adjacent risk dimensions. A central MGX risk gate should consume both, preserve independent vetoes and produce one final risk disposition. Do not collapse account-specific prop constraints into portfolio exposure calculations.

## 6. OMNIBRAIN, councils and pre-trade council: distinct stages with a boundary risk

- `omnibrain.py::evaluate_review` evaluates evidence completeness, independent review, strategy-validation requirements, conflicts and risk/audit vetoes.
- `omnibrain_runtime.py::OmniBrainCoordinator` persists research planning, desk output/status and review lifecycle to the Phase 3 journal.
- `councils.py` validates asset-council membership, independence and lifecycle transitions.
- `pre_trade_council.py::evaluate_pre_trade_council` evaluates the 16-seat proposal/opinion process and separate independent risk review.

These are not interchangeable. The overlap risk is that more than one component may appear to own the final decision.

**Recommendation:** OMNIBRAIN remains the sole MGX coordinator and final research-disposition owner. Council modules provide structured specialist inputs. The independent risk/prop gate retains veto authority. The pre-trade council must not create an alternate execution authorization path. All stages must emit/consume the same canonical decision envelope and preserve `execution_allowed=false` pending human approval.

## 7. Source health and backup: complementary

- `source_health.py` owns the persistent source registry and append-only observation journal.
- `source_health_backup.py` validates, backs up and restores that journal non-destructively.

The backup module imports and verifies the primary registry; it is not a duplicate source registry. Keep both.

## 8. Proposed ownership map

| Domain | Canonical owner | Other components |
|---|---|---|
| Candle/pivot primitives | One future shared market-structure contract | Compatibility adapters for GeometryCandle/Candle |
| Trendline geometry/lifecycle | Chart Geometry, subject to parity migration | Market Structure consumes it |
| Order blocks and structure events | Market Structure | Board and desks consume outputs |
| Persisted market evidence intake | Market Board Service | Reads canonical IntegratedStore |
| Multi-symbol board analysis | Market Intelligence Board | UI/report consumers |
| Research routing policy | Market Halls | Future dispatcher only; no runtime claim |
| Currency exposure measurement | Portfolio Currency Exposure | Risk policy consumes measurement |
| Currency exposure limits | Currency Exposure Risk | Central risk gate consumes decision |
| Account/prop survival | Account Survival | Central risk gate consumes decision |
| Research orchestration/final research disposition | OMNIBRAIN Runtime + canonical decision contract | Councils and desks are inputs |
| Council composition/lifecycle | Councils | No independent execution authority |
| 16-seat pre-trade evaluation | Pre-Trade Council | Produces structured review input |
| Source journal | Source Health | Backup module is lifecycle support |

## 9. Safe remediation sequence

1. Preserve the current public APIs and all existing tests.
2. Build a call-site/import inventory for the duplicate pivot and trendline functions.
3. Extend parity tests across schema conversion, cutoffs, ties, timestamps and malformed candles.
4. Introduce the canonical shared contract and compatibility adapters.
5. Migrate one consumer group at a time; compare old/new outputs on deterministic fixtures.
6. Run the full Python suite and structural inventory.
7. Remove legacy functions only after zero remaining imports/callers and explicit owner approval.
8. Update the canonical integration registry and dependency graph in the same change series.

## 10. Explicit non-actions and limitations

- No source file was deleted or rewritten.
- No production calculation was changed.
- No branch was merged into `main`.
- This audit does not establish that autonomous agents, live feeds, workers or broker connections are deployed.
- It does not establish MetaEditor compilation, Strategy Tester validation or live/demonstration trading readiness.
- Exact duplicate-blob scans do not detect semantic duplication; this document records the source-level overlaps inspected here.


## 11. Remediation progress recorded after this audit

A separate implementation PR, [#244](https://github.com/hidooch980/forex-auto-trrea/pull/244), now makes `chart_geometry` the canonical candle-validation and confirmed-pivot implementation. `market_structure` retains its public candle/pivot/error APIs as compatibility adapters, and order-block/trendline candidate APIs remain present. Cross-module parity tests cover multiple pivot windows and point-in-time cutoffs.

At the latest refresh, the PR's Python checks, MGX Registry Tests and MGX Broker Intelligence Tests completed successfully. The PR remains Draft and unmerged. This is a source/CI validation result only; it is not MetaEditor, Strategy Tester, terminal, broker or production runtime verification.

The separate trendline algorithms remain intentionally unmerged: `market_structure.detect_trendlines` uses the latest two confirmed pivots, while `chart_geometry.build_trendline_candidates` enumerates prior confirmed pivot pairs and emits richer geometry-line records. A future consolidation requires consumer-by-consumer output mapping and explicit compatibility tests.


## 12. Trendline calculation ownership remediation

The follow-up implementation in [PR #244](https://github.com/hidooch980/forex-auto-trrea/pull/244) now routes the legacy `market_structure.detect_trendlines` API through `chart_geometry.build_latest_pivot_trendlines`. The legacy latest-two-confirmed-pivots selection and dictionary output contract are preserved, while candle validation, pivot discovery, slope/projection and touch calculation are owned by chart geometry. The broader `build_trendline_candidates` all-prior-pairs research mode remains a separate selection policy; it is not falsely described as behaviorally identical. Compatibility tests compare the adapter output with the canonical helper and verify domain-error behavior.

The latest follow-up commit is `b636f81a2f123d835a7cf445bb21c00b785d0c81`. Its Python push workflow is still running at the time of this update. Do not treat the additional trendline change as fully CI-verified until that run completes successfully.
