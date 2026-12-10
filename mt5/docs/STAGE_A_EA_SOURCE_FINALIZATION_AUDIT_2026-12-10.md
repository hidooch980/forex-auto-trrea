# MGX Stage A EA source finalization audit — 2026-12-10

## Scope and evidence boundary

This is a static source and GitHub CI audit of the exact reviewed PR #238 head. It is not a MetaEditor compile, MT5 terminal run, Strategy Tester run, or broker demo test.

Reviewed source checkpoint:
- PR #238 head: `aa1448dff106df7879fb5e047db8eb24bfc99e2a`
- PR #238 base: PR #200 head `d1fa42f304f251f3043988bef0e57ed33e7233ea`
- PR #238 remains Draft, open, unmerged.

## Broker mutation inventory

Static inventory in `mt5/Experts/MGX_Risk_Manager.mq5` found these five CTrade mutation call sites:

| Mutation | Source path | Stage A boundary |
|---|---|---|
| `trade.Buy()` | `PlaceEntryUnderLock` | Function returns before broker submission when `MGX_EXECUTION_BUILD_ENABLED=false` |
| `trade.Sell()` | `PlaceEntryUnderLock` | Same compile-time guard |
| `trade.PositionModify()` | `ManagePositions` | Function returns before position management when compile-time lock is false |
| `trade.OrderDelete()` | `RequestPartialFillResidualCancel` | Explicit compile-time guard added in PR #238 |
| `trade.PositionClose()` | `OnChartEvent` | Event handler rejects both chart controls before any close path when compile-time lock is false |

The source constants remain:
- `MGX_EXECUTION_BUILD_ENABLED=false`
- `InpStartEnabled=false`
- `InpAllowNewEntries=false`

The trade-transaction callback processes broker evidence and local journals; it does not add another CTrade mutation call site. The close button remains a two-click confirmation path in builds where execution is later separately authorized; in Stage A the top-level compile-time guard blocks it.

## Account and risk-state boundary

- EA initialization rejects any margin mode other than `ACCOUNT_MARGIN_MODE_RETAIL_HEDGING`.
- The risk-state initializer now applies the same hedging-only restriction.
- Risk snapshots are account/Magic/server/currency scoped, checksummed, flushed, and replaced through a temporary file under an exclusive lock.
- Daily and lifetime drawdown latches use fail-closed validation; missing or malformed state blocks new entries.
- Entry coordination uses an account-wide compare-and-swap lock and does not reclaim a non-zero lock by timeout.
- The one-time initializer requires explicit confirmation, refuses to overwrite an existing durable state, and defaults the daily lock to active.
- The separate lifetime drawdown reset script requires explicit confirmation, an exact account-scoped approval phrase, all EAs detached, a flat account with no pending orders, a valid checksum, and a pre-reset backup. It preserves the historical peak and daily lock while resetting only the lifetime drawdown latch.

## Order lifecycle and recovery

- The local lifecycle journal is append-only and SHA-256 hash chained.
- Corrupt or inconsistent journal replay locks the lifecycle.
- `FILLED` is deliberately not terminal; a fill does not prove that the position is closed.
- Partial fills are accumulated from deal history; duplicate deal replay is treated idempotently.
- Residual cancellation is journaled as `CANCEL_PENDING` before the broker request and only progresses after broker history reports cancellation.
- A position is marked `CLOSED` only after position identifiers, live positions, pending orders, and historical opened/closed volume are reconciled.
- Unknown order outcomes retain a persistent latch; absence of a broker comment match is not treated as proof of rejection.

## CI evidence on this head

GitHub Actions for `372568910a61c9bd7a7132a09b78d62dc52c3c65`:
- Python checks: success.
- MT5 source validation: success.
- MT5 source validation executed 195 source-contract tests successfully.
- The source-validation log reports that `pwsh` was unavailable on that runner, so the PowerShell parser check was skipped in that run.
- The Python checks include the `mgx/tests` suite (1,116 tests) and the additional repository test groups; the run completed successfully.

These results validate source contracts and Python reference models only. They do not prove MQL5 compiler acceptance or actual terminal behavior.

## Known limitations and outstanding verification

1. **No MetaEditor compile:** Windows and MetaEditor are not currently available to the owner. G2 is not passed.
2. **No Strategy Tester run:** G3 is not passed.
3. **No MT5 terminal/device or broker demo verification:** G4/G6 remain unverified.
4. **No runtime crash/restart/concurrency proof:** file-lock behavior, terminal file semantics, broker callback ordering, and multi-chart races still require MT5 runtime testing.
5. **No trusted anti-rollback anchor:** a locally stored hash chain detects record alteration/reordering but cannot independently prove that a valid tail was not removed if the journal and its external recovery markers are both tampered with. The current threat model documents this limitation.
6. **Stage A intentionally does not manage existing positions:** `ManagePositions` returns immediately under the compile-time lock. This build is not a protective live-position manager and must not be attached to a live account with the expectation that it will trail, break even, or close positions.
7. **No profitability or strategy validation claim:** signal logic and risk calculations have not been validated against real broker execution or representative market history.



### Additional risk-accounting limitation found in the sizing review

8. **Existing-position aggregate risk is gross stop-loss only.** `AggregateOpenRiskAllowed()` calls `OrderCalcProfit()` from each open position's entry price to its current SL and sums the negative P/L. It does not add that position's commission/fees, accrued or expected swap, or adverse stop-execution slippage. New-entry risk estimation does include configured cost reserves, but those settings are not a validated per-symbol cost model for every manual/other-EA position on the account. Consequently, the account-wide aggregate percentage can understate total account risk when other positions are open. This is a source-review finding, not a measured broker result. It must remain an explicit blocker for any later execution authorization; do not treat the current aggregate-risk percentage as fully cost-adjusted account risk.

9. **Fixed-lot sizing is bounded by the aggregate gate, not by `InpRiskPercent`.** `CalculateLots()` returns normalized `InpFixedLots` directly in fixed mode. The subsequent pre-entry gate still requires verified cost assumptions, computes projected cost-adjusted risk, and checks aggregate open risk. However, the fixed-lot mode does not enforce the per-trade percentage budget represented by `InpRiskPercent`. The owner must understand this distinction before any later execution review; this audit does not change the mode or invent a new per-trade cap.

10. **Audit checkpoint identity corrected.** The source checkpoint at the top of this document now identifies the actual PR #238 head reviewed for this follow-up, rather than the earlier intermediate commit.



### Position-management and restart-recovery review

11. **Stage A deliberately disables all position management.** `ManagePositions()` returns before reading ATR or enumerating positions while `MGX_EXECUTION_BUILD_ENABLED=false`. Thus break-even and trailing-stop behavior below the guard is source-present but dormant and unverified. This Stage A artifact does not protect an already-open position, including positions opened manually or by another EA.

12. **Missing original-R baseline fails closed rather than guessing.** When a managed position has no persisted `PositionRiskKey`, `ManagePositions()` writes a negative sentinel where possible, sets `stateHealthy=false`, and skips R-based management. It does not infer the original risk distance from a potentially tightened current SL. The trade-transaction path can establish a baseline from the opening deal's live position and initial SL; if no SL exists or persistence fails, it latches the EA unhealthy. This is conservative, but must be exercised through restart and partial-fill scenarios in MT5 before execution authorization.

13. **Position-modification confirmation is checked, but broker-runtime semantics remain unverified.** `ManagePositions()` checks the `CTrade` boolean and requires `TRADE_RETCODE_DONE` before recording `SL_MODIFIED`. It also checks the maximum of stop and freeze levels. Whether those checks behave correctly across symbol tick sizes, market gaps, changing freeze levels, and broker-specific retcodes requires terminal/broker tests; static source inspection cannot establish that.

14. **Close requests are not equivalent to confirmed closure.** The chart close path treats `DONE`, `DONE_PARTIAL`, and `PLACED` as accepted request outcomes, not proof the position is flat. The transaction/lifecycle reconciliation path must complete before a close is considered terminal. Test partial close, delayed deal history, duplicate callbacks, and restart between request and confirmation.

15. **No dedicated partial-close management feature was found in the reviewed `ManagePositions()` path.** The visible manager implements break-even and trailing-stop modification only. Any future partial-close requirement must be separately specified and tested; do not infer it from the close button or order-lifecycle partial-fill handling.

16. **No restart/concurrency proof.** Global-variable persistence, terminal shutdown timing, multiple chart instances, position identifier stability, and event ordering remain runtime-only verification items. The existing fail-closed paths reduce risk but do not replace crash/restart tests.

## Decision

The reviewed source is **Stage A source-review complete for the scope above**, with the broker-mutation guard and hedging-only initializer correction included. It is **not a compiled EA and not approved for live or demo execution**. Keep the execution lock closed. Keep PR #238 Draft and unmerged until the owner completes later Windows/MetaTrader verification and explicitly decides the PR disposition.
