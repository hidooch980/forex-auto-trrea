# MGX MT5 Product Completion Plan

**Status date:** 2026-12-03  
**Target operating model:** GitHub-only source and CI; local MetaTrader 5 terminal; no VPS, domain, hosted API, remote database, paid runtime, or always-on web service.

## Product definition

MGX is a local MT5 Expert Advisor and research tool. GitHub stores source, documentation, tests, and source packages. MetaTrader runs on the user's own computer or supported device. The terminal must be running and connected for tick-driven management. GitHub Actions never executes trades.

The deliverable is not a hosted platform. The primary user-facing artifact is the MQL5 source compiled locally by MetaEditor into an EX5 file. An EX5 must never be claimed or published until its exact binary and compiler evidence exist.

## Product modules

| Module | Responsibility | Required evidence |
|---|---|---|
| EA Core | Lifecycle, symbol metadata, indicators, trade requests | MetaEditor compile; deterministic tester cases |
| Signal Lab | Transparent baseline and pluggable strategies | Frozen strategy spec; out-of-sample results |
| Account Risk Brain | Aggregate equity, exposure, daily loss, drawdown and circuit breaker | Multi-symbol/multi-EA tests; restart tests |
| Execution Guard | Stops/freeze levels, volume steps, filling mode, retcodes, duplicate prevention | Broker-demo execution matrix |
| Position Manager | Break-even, trailing, close/partial close policy | Long/short, netting/hedging tests |
| Portfolio Supervisor | Correlation, currency exposure, concentration, total open risk | Multi-symbol portfolio simulations |
| Event Guard | Optional economic calendar and news blackout | Verified provider provenance, stale-data fail-closed tests |
| Black Box Ledger | Decision, signal, request, fill, modification, close and error records | Append-only local records and replay tests |
| Chart Console | Status, permissions, risk state, pause, close controls | Usability and fail-safe interaction tests |
| Build & Release | Source ZIP in Actions; local EX5 compile instructions | Reproducible source artifact and signed build evidence if applicable |

## Current verified scope

- Standalone source exists at `mt5/Experts/MGX_Risk_Manager.mq5`.
- New-entry inputs default to false and runtime controls are present.
- The EA contains an EMA/RSI baseline, ATR-based protective levels, risk/fixed-lot sizing, spread/session/margin filters, same-terminal account+Magic shared daily loss/drawdown and aggregate open SL-risk guards, cross-chart entry mutex, per-bar persistent request intent, initial-risk persistence by position identifier, local CSV deal/event audit, broker stop/freeze/tick-size checks, break-even/trailing, chart status and scoped close controls.
- GitHub Actions source-contract tests and source ZIP packaging are configured.
- The EA source-validation workflow passed on commit `a91ae2235727aaf3a057e6e2a83d59740db383e7`, including the Strategy Arena unit tests. Project-wide Python checks are being verified separately.
- A source identifier defect in reward/risk validation was corrected and a regression test added.

## Known limitations / open engineering risks

1. **Risk aggregation boundary:** daily equity state and open stop-risk are shared across symbols only within the same MT5 terminal, account login and Magic Number. Other Magic Numbers, manual positions, other terminals and other devices are excluded; no cross-terminal portfolio coordinator exists.
2. **Daily trade count and total position caps cover this Magic Number only.** They do not include manual trades or other EAs.
3. **Daily loss/drawdown locks block new entries but do not liquidate open positions.** Existing broker-side SL/TP remains the per-position protection.
4. **No currency exposure, correlated-position or portfolio concentration cap exists yet.** Aggregate open SL risk uses OrderCalcProfit for matching Magic Number positions and fails closed if a position has no SL or conversion cannot be calculated.
5. **Stop-distance validation needs broker-specific testing.** Bid/ask spread, stops level, freeze level, tick size and execution mode can cause rejected modifications or entries.
6. **Initial risk persistence has been added by position identifier.** If the record is missing after abnormal termination or manual Global Variable deletion, fallback recovery uses the current SL distance and logs that original R history may be unavailable.
7. **Duplicate prevention is conservative, not full broker reconciliation.** A persistent request intent per symbol/timeframe bar, persisted last-bar marker and same-terminal cross-chart mutex prevent routine repeat sends; uncertain broker responses still require reconciliation against orders/deals/history before any manual retry.
8. **Local CSV audit logging is implemented** for entry intents/results, deal events, risk locks, pause changes and SL changes. It is not cryptographically immutable and no signed append-only ledger is implemented.
9. **No news/calendar data source or AI/cloud signal integration is connected.**
10. **MQL5 compilation, Strategy Tester, broker demo, restart, netting/hedging and device tests are not evidenced by Python source tests.**

These are release blockers for any claim of account-wide risk control or production readiness.

## Release gates

- **G0 — Scope and governance:** local-only architecture; live trading disabled by default; sensitive actions require explicit user control.
- **G1 — Source quality:** static tests, input validation, no remote endpoints, no unsafe martingale/grid/recovery logic.
- **G2 — MQL5 compile:** MetaEditor compile with zero errors; warnings reviewed; compiler/build details retained.
- **G3 — Strategy Tester:** deterministic scenarios for long/short, no signal, spread widening, gaps, rejected orders, stops/freeze levels, daily rollover, drawdown, restart and history availability.
- **G4 — Demo terminal:** broker demo on supported symbol types; netting and hedging where available; partial fills/requotes/disconnects/reconnects.
- **G5 — Independent audit:** account-level exposure, duplicate prevention, state integrity, permissions, emergency stop and logs.
- **G6 — Release packaging:** source ZIP plus exact EX5 only after verified compile; version, commit SHA, checksums and install guide.
- **G7 — Live enablement:** remains disabled until all prior gates pass and the user explicitly approves. No AI component can independently enable live trading.

## Recommended implementation order

### P0 — Safety correctness
- Persist initial risk per position ticket/identifier and preserve it across restart.
- Validate broker stops/freeze levels against current Bid/Ask and tick-size normalization.
- Add request lifecycle state and duplicate-order prevention for uncertain retcodes/restarts.
- Clarify and implement account-wide vs per-symbol risk scopes as explicit configuration, defaulting to account-wide limits.
- Add account-wide open-risk and exposure limits; fail closed if symbol tick-value or conversion data is unavailable.
- Shared emergency pause blocks new requests; the close control shows current-symbol/Magic scope and requires a timed second-click confirmation.

### P1 — Portfolio and observability
- Multi-symbol supervisor with total open risk, per-currency exposure, correlated exposure and concentration caps.
- Append-only local trade-decision ledger: timestamp UTC/server-time offset, symbol, timeframe, strategy/version, input snapshot, signal, risk decision, request ID, broker retcode, deal/order IDs, fills, modifications and close reason.
- Export CSV/JSON locally from the terminal; no remote upload by default.
- Daily/weekly reports net of commission, swap and fees; distinguish realized/unrealized PnL.

### P1 — Strategy validation
- Strategy registry with immutable strategy IDs and parameter versions.
- Walk-forward and frozen holdout evaluation; include spread, commission, swap, slippage and latency assumptions.
- Guard against look-ahead, survivorship bias, data leakage, overfitting and multiple-testing selection.
- Offline Strategy Arena now compares normalized closed-trade CSV candidates on net expectancy, R multiples, profit factor, realized drawdown, fifth-percentile R and sample size. It has deterministic synthetic tests, no network/broker access and no automatic live promotion.

### P2 — Optional intelligence
- Optional news/calendar adapter only when a permitted and verified data source is selected.
- Separate facts, interpretations, forecasts and rumors; stale or missing calendar data must fail closed for news-sensitive strategies.
- Council outputs must include source IDs, timestamp, data quality, bull/base/bear cases, invalidation, confidence calibration and NO-TRADE.
- No claim that AI predicts markets reliably; AI is advisory and cannot bypass the EA risk engine.

## Acceptance criteria

A release candidate is acceptable only when:
- all P0 controls are implemented and covered by tests;
- MQL5 compiles with zero errors;
- Strategy Tester reports and demo evidence are attached to the exact commit;
- account-level and symbol-level scopes are unambiguous and verified;
- restart, reconnect, rejected order and duplicate request tests pass;
- emergency stop and position close behavior are verified;
- source artifact and EX5 checksums map to the same release version;
- live trading remains off until explicit user approval.

## Status vocabulary

Use only: **Not Implemented**, **Design Specified**, **Source Implemented**, **CI Source Tested**, **MQL5 Compiled**, **Strategy Tester Verified**, **Demo Account Tested**, **Device Tested**, **Production Verified**, **Blocked**.

Never convert a design document or Python source test into a claim of compiled, demo-tested, profitable or production-ready software.
