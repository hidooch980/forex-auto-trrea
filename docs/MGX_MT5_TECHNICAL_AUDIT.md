# MGX MT5 Technical Audit — Post-remediation source review

## Scope and evidence boundary

Reviewed the current branch source for `mt5/Experts/MGX_Risk_Manager.mq5`, its Python source-contract tests and its local-only documentation. This is a source review only. It is not a MetaEditor compile, Strategy Tester run, broker-demo test, device test or financial-performance assessment.

## Implemented source controls

- Two independent entry inputs default to false; chart runtime switch and MT5 terminal/account permissions are additional gates.
- Same-terminal shared pause state is keyed by account login + Magic Number and fails closed if absent.
- Daily equity baseline, peak drawdown state, total-position cap, daily entry count and aggregate open SL risk are shared across symbols for the same account + Magic Number.
- A short-lived atomic Global Variable mutex serializes entry checks between chart instances sharing the same account + Magic Number.
- Processed-bar timestamp and per-bar request intent persist in terminal Global Variables to suppress duplicate sends for the same symbol/timeframe bar after restart.
- Initial risk is stored by position identifier so R-multiple calculations do not use the moving SL after break-even/trailing. Missing state is logged and falls back to current SL distance.
- Aggregate open SL risk is estimated in account currency with `OrderCalcProfit`, including projected risk for the proposed new order; a matching-Magic position without an SL or an uncalculable risk blocks new entries.
- Local CSV audit records order intents/results, deal events, risk locks, pause changes and SL changes. Files remain in the local terminal's `MQL5/Files`.
- Price normalization uses symbol tick size; entry and SL-modification distance checks consider broker stops and freeze levels.
- Partial-fill retcodes are recognized; order/deal events are logged through `OnTradeTransaction`.
- No HTTP, WebRequest, sockets, hosted API, VPS dependency, martingale or grid recovery logic is present.

## Remaining findings

### F-01 — Risk aggregation boundary
**Severity:** High  
Risk is shared only inside one MT5 terminal for one account login and one Magic Number. Manual positions, other Magic Numbers, other terminals/devices and other MT5 installations are not included. No cross-terminal portfolio coordinator exists.

### F-02 — Initial-risk recovery is best-effort if local state is missing
**Severity:** Medium  
Initial risk is persisted by position identifier and recovered on trade-deal events. If terminal Global Variables are manually deleted or unavailable after an abnormal sequence, fallback uses the current stop distance; the original R baseline may not be reconstructable.

### F-03 — Uncertain broker response reconciliation is incomplete
**Severity:** High  
A persistent request intent per symbol/timeframe bar, last-bar persistence and an atomic same-terminal mutex reduce routine duplicate submissions. Shared pause and risk limits are rechecked while holding the mutex. They do not prove whether a broker accepted an order after a timeout or ambiguous server response. The operator must reconcile orders, positions, deals and history before any manual retry. A complete request-state machine is still required.

### F-04 — Broker constraints are source-implemented but not broker-verified
**Severity:** High  
Tick-size normalization and stops/freeze-level checks are present. Trade mode and filling policy are inspected/configured. Broker-specific execution modes, dynamic stop levels, requotes, gaps, partial fills and freeze behavior still require MetaEditor and demo testing.

### F-05 — Daily loss / drawdown lock does not liquidate open positions
**Severity:** Medium  
By design the lock blocks new entries and continues protective position management. It does not automatically close open positions. This must not be described as a hard liquidation guarantee.

### F-06 — Portfolio exposure model remains incomplete
**Severity:** High  
Aggregate open stop-risk is estimated for positions with this Magic Number using broker profit conversion. Currency exposure, correlation, concentration, manual trades and other Magic Numbers are not included.

### F-07 — Local persistence is not cross-device or tamper-proof
**Severity:** Medium  
Global Variables and CSV audit files are local to the MT5 terminal installation. They are not cryptographically immutable, remotely backed up or synchronized. A terminal migration needs an explicit backup/restore procedure.

### F-08 — Strategy performance has not been validated
**Severity:** High  
EMA/RSI/ATR is a transparent baseline only. No Strategy Tester, out-of-sample, walk-forward, costs, demo forward or independent profitability evidence is attached.

## Release decision

**NOT READY for live trading.** Source safeguards have improved, but compilation and broker execution remain unverified. Keep both new-entry inputs false and keep live trading disabled until all release gates pass.

## Remaining implementation / verification order

1. Run latest GitHub Actions source tests and inspect the source ZIP artifact.
2. Compile exact branch commit in MetaEditor; fix every compiler error and review warnings.
3. Run Strategy Tester across symbols/timeframes with spread, commission, swap and slippage assumptions.
4. Demo-test netting/hedging, partial fills, ambiguous responses, restarts, disconnections, daily rollover, stop/freeze constraints and cross-chart concurrency.
5. Complete broker order-state reconciliation and account/currency/correlation exposure controls.
6. Independent security and risk review.
7. Only then consider a separately approved release; never auto-enable live trading.
