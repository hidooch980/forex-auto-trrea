# MGX MT5 Technical Audit — Baseline 1.00

## Scope

Reviewed source: `mt5/Experts/MGX_Risk_Manager.mq5` and `mt5/tests/test_ea_source.py` on branch `mgx/metatrader-ea-offline-v1`.

This is a source review only. It is not a MetaEditor compile, Strategy Tester run, broker-demo test, or financial-performance assessment.

## Positive controls observed

- Two independent new-entry inputs default to false.
- Runtime entry toggle, terminal/account trade permission checks and daily lock exist.
- No HTTP/WebRequest/socket client appears in the EA source.
- No martingale/grid/recovery multiplier logic appears.
- Position management is scoped to the chart symbol and, by default, this EA's Magic Number.
- Volume normalization uses broker min/max/step and tick-value/tick-size inputs.
- Entry attempts inspect trade result retcodes.
- Daily baseline and equity peak are persisted in terminal Global Variables.

## Findings

### F-01 — Risk aggregation is not account-wide
**Severity:** High  
**Evidence:** Global-variable key includes account login, Magic Number and `_Symbol`; position and deal counters filter the current chart symbol and Magic Number.  
**Impact:** Several charts/symbols or multiple EA instances can each consume their own configured daily loss, drawdown and trade-count budget.  
**Required remediation:** Introduce a shared account-level risk coordinator and explicit per-account/per-strategy/per-symbol budgets. Reserve risk atomically before sending a request. Fail closed if shared state is unavailable.

### F-02 — R multiple is not stable after SL modification
**Severity:** High  
**Evidence:** `ManagePositions` calculates risk as `MathAbs(open-sl)`; after break-even/trailing changes SL, the denominator shrinks.  
**Impact:** Later break-even/trailing thresholds no longer refer to original initial risk.  
**Required remediation:** Persist immutable initial risk distance/cash per position identifier at entry; recover it after restart; never derive initial R from the moving stop.

### F-03 — No durable duplicate-request protection
**Severity:** High  
**Evidence:** No durable request intent/idempotency record is written before `trade.Buy/Sell`.  
**Impact:** A timeout or uncertain response can leave the terminal unable to distinguish an accepted order from a failed request; retries may duplicate exposure.  
**Required remediation:** Persist request intent and a deterministic request key before send; reconcile active orders/deals/history after uncertain retcodes and restart; do not retry until reconciled.

### F-04 — Broker stop/freeze constraints need stronger validation
**Severity:** High  
**Evidence:** Entry SL/TP is based on ask/bid entry price and stops level; no explicit freeze-level handling is present.  
**Impact:** Broker-specific stop distance, spread, tick-size and freeze constraints may reject orders or modifications.  
**Required remediation:** Validate current quote side, stops level, freeze level, tick-size rounding, trade mode and filling policy before request; test per broker/symbol.

### F-05 — Daily loss lock does not close positions
**Severity:** Medium  
**Evidence:** `RefreshRiskState` sets `dailyLock`; `OnTick` returns before new entries but continues position management.  
**Impact:** Existing positions remain exposed after threshold breach. This may be intentional, but must not be described as a hard liquidation stop.  
**Required remediation:** Keep default behavior as block-new-entries; expose a separately configured emergency liquidation policy with explicit confirmation and demo validation. Do not silently auto-liquidate.

### F-06 — No portfolio exposure or correlated-risk cap
**Severity:** High  
**Evidence:** Current position count and risk calculations are chart-symbol scoped.  
**Impact:** Correlated symbols and repeated currency exposures can accumulate.  
**Required remediation:** Add account-level total open risk, currency exposure, concentration and correlation limits.

### F-07 — Local state key and persistence boundary
**Severity:** Medium  
**Evidence:** Terminal Global Variables are local to the terminal installation and keyed by account/Magic/symbol.  
**Impact:** State is not synchronized across devices or terminals; manual deletion or terminal migration can reset baselines.  
**Required remediation:** Detect missing/inconsistent state; initialize safely; expose state health; document migration/backup and avoid assuming cross-device synchronization.

### F-08 — Static test regex needs correct word-boundary expression
**Severity:** Low  
**Evidence:** Existing test uses a double-escaped raw regex pattern for the stale identifier check.  
**Impact:** It does not express the intended Python regex word boundary.  
**Required remediation:** Use `r"\bInpRewardRisk\b"` and keep a regression assertion for the declared identifier.

## Release decision

**Decision: NOT READY for live trading.**

The EA is a source-level baseline with useful safeguards, but account-wide risk, initial-risk persistence, duplicate-request reconciliation, broker constraint handling and portfolio exposure are still unresolved. Compile and runtime evidence are also missing.

Recommended next implementation sequence: F-08 test correction, F-02 initial-risk persistence, F-04 broker validation, F-03 request reconciliation, then F-01/F-06 shared account risk coordinator. Keep new entries disabled by default throughout.
