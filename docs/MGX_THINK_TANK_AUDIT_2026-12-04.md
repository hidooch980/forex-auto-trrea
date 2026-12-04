# MGX Think Tank Engineering Audit — 2026-12-04

## Executive verdict
**Status: research foundation only; not production-ready and not authorized for live trading.**

Scope reviewed: current MGX package modules, market-structure/analysis/data-quality implementations, broker due-diligence and execution-lab contracts, local intelligence ledger, governance primitive, asset registry, tests, documentation and GitHub Actions status on `mgx/metatrader-ea-offline-v1`.

## Findings and remediation

### Critical — historical look-ahead in Order Block lifecycle
**Finding:** Order Block status previously inspected all candles after each historical displacement candle. If an earlier candidate was evaluated as though it were known at that historical time, later mitigation/invalidation information leaked into the result.
**Remediation:** `detect_order_blocks(..., as_of_index=...)` now limits pivot discovery, candidate discovery and lifecycle status to the inclusive cutoff. Results record `as_of_index` and `as_of_timestamp_utc`. Default cutoff is the latest available candle.
**Remaining gate:** Every historical simulation must pass the correct decision-time cutoff. This fix addresses this function's leakage path, not every possible look-ahead source in a future backtest engine.

### High — permissive parameter types
**Finding:** Some numerical windows could accept booleans or non-integer values and fail later with low-quality runtime errors or ambiguous behavior.
**Remediation:** Added strict integer-window checks in analytical units and pivot detection; finite/bounded threshold checks in market structure and candle quality; regression tests cover representative invalid values.

### High — data-quality gate is not yet a mandatory pipeline boundary
**Finding:** The diagnostic module and documentation exist, but there is no end-to-end strategy pipeline integration proving that a `review_required` dataset is quarantined before any future signal/EA consumer.
**Required:** Build a single validated market-data envelope and enforce fail-closed quality status at every analysis/backtest/EA handoff. Add bypass tests.

### High — governance primitive is not system-wide enforcement
**Finding:** `governance.py` explicitly documents that it is not integrated into every route, worker, broker adapter or UI action.
**Required:** Map every sensitive action boundary, enforce trusted approval verification server-side, persist actor/action/scope/expiry and test bypasses. Live order path remains unimplemented and denied by this foundation.

### High — local ledger is tamper-evident, not immutable production storage
**Finding:** Hash chaining detects edits only when a trusted head is retained independently. A writable local file can be rewritten and re-hashed.
**Required:** Authenticated actors, concurrency-safe append storage, protected retention, signed external checkpoints, backup/restore drills and integration tests.

### Medium — broker intelligence is a rubric, not broker research
**Finding:** Synthetic tests prove scoring mechanics only. No actual broker/legal entity, regulator register, jurisdiction, withdrawal evidence or demo execution has been researched in this project state.
**Required:** Evidence-backed dossier per exact legal entity and client jurisdiction; independent reviewer; no recommendation from score alone.

### Medium — execution lab lacks complete total-cost and provenance normalization
**Finding:** Current CSV metrics cover spread, slippage, rejects/requotes and latency by stratum. Commission, swaps, financing, conversion, market impact, clock drift and dataset selection bias remain external or incompletely modeled.
**Required:** Provenance manifest, demo/live distinction, fee normalization, synchronized clocks, missingness analysis and independent methodology review.

### Medium — asset registry validates metadata shape, not market availability
**Finding:** The registry has no provider feed and cannot prove that instruments are currently tradable, liquid, canonical, or available in a specific broker account. Non-EVM contract validation is explicitly incomplete.
**Required:** Approved data-source adapter, venue-specific identity resolution, timestamped snapshots, delisting/quarantine policy and independent source reconciliation.

### Medium — analytical units are not calibrated forecasts
**Finding:** ATR, efficiency ratio, relative volume, sweep candidates and confirmed-level breaks are descriptive. No calibrated probabilities, expectancy, profitability or validated strategy performance are established.
**Required:** Frozen datasets, point-in-time features, walk-forward and untouched holdout evaluation, costs, regime breakdowns, multiple-testing controls and independent replication.

## Verified controls
- PR #13 remains open, draft and unmerged.
- Work remains on `mgx/metatrader-ea-offline-v1`.
- Live-order path in governance foundation is unconditionally denied.
- Broker MT5 handoff remains disabled and contains no credentials/order permissions.
- Market-structure and analytical modules label their outputs research-only.
- No live data feed, broker account, MT5 terminal, paid provider, external hosting or order route is connected by these MGX modules.
- Latest earlier verified CI before this audit's new commits passed; the new audit-fix head requires its own CI result before acceptance.

## Acceptance gates before advancing to signal/confluence development
1. Latest branch-head Python and MGX test workflows both pass.
2. Add point-in-time market-data envelope with mandatory provenance and quality quarantine.
3. Add historical replay API with explicit as-of semantics across every feature and zone lifecycle.
4. Integrate governance into all sensitive action boundaries and add bypass tests.
5. Upgrade ledger persistence/anchoring and test concurrency/recovery.
6. Build a realistic, cost-complete, bias-controlled backtest harness with frozen holdout.
7. Independent adversarial review signs off each gate.

## Scope disclaimer
This audit is a code/documentation/CI review of the inspected repository state. It is not a financial audit, broker endorsement, security certification, legal opinion, or evidence of live trading readiness.
