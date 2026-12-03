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
| Broker Intelligence | Legal-entity/regulatory due diligence, client protection, cost/execution/withdrawal research, evidence scoring and MT5 handoff contract | Primary-source evidence, freshness, hard-stop tests, independent review and demo execution matrix |

## Current verified scope

- Standalone source exists at `mt5/Experts/MGX_Risk_Manager.mq5`.
- Broker due-diligence foundation exists at `mgx/brokers.py`: evidence-weighted scoring, criterion-specific evidence source requirements, 365-day freshness handling, hard-stop status and a permanently disabled MT5 handoff contract. It has not yet assessed real broker dossiers or connected to the EA.
- New-entry inputs default to false and runtime controls are present.
- The EA contains an EMA/RSI baseline, ATR-based protective levels, risk/fixed-lot sizing, spread/session/margin filters, same-terminal account+Magic shared daily loss/drawdown and aggregate open SL-risk guards, cross-chart entry mutex, per-bar persistent request intent, initial-risk persistence by position identifier, local CSV deal/event audit, broker stop/freeze/tick-size checks, break-even/trailing, chart status and scoped close controls.
- GitHub Actions source-contract tests and source ZIP packaging are configured.
- The EA source-validation workflow passed on commit `a91ae2235727aaf3a057e6e2a83d59740db383e7`, including the Strategy Arena unit tests. Project-wide Python checks passed on branch head 5e552ab5398c6f170b39244855c48c4077b019ef.
- A source identifier defect in reward/risk validation was corrected and a regression test added.

## Broker Intelligence limitations

- No real broker has been researched, scored or endorsed by this implementation.
- No regulator/provider data is fetched automatically; the current engine evaluates evidence supplied to it.
- Country-specific client entity, product permissions, compensation eligibility and legal restrictions still require primary-source and qualified human review.
- Execution quality and withdrawals require properly designed independent tests; marketing claims and user anecdotes do not prove them.
- The EA does not yet consume broker handoff profiles. Future integration must compare profile assumptions with live MT5 terminal symbol/account metadata and fail closed on mismatch.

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

## Remaining implementation and verification order

### P0 — Safety correctness
- **Source Implemented / CI Source Tested:** initial risk is stored by position identifier and used for stable R-multiple calculations. Recovery from deleted/missing state remains best-effort.
- **Source Implemented / CI Source Tested:** tick-size normalization, trade-mode checks and stops/freeze-distance validation. Broker-specific runtime behavior still needs demo evidence.
- **Partially Implemented:** persistent last-bar marker, per-bar request intent and atomic same-terminal cross-chart mutex reduce duplicate submissions. Full order-state reconciliation after ambiguous broker responses is still missing.
- **Partially Implemented:** shared account controls cover one MT5 terminal + account login + Magic Number across symbols. They do not include manual positions, other Magic Numbers or other terminals.
- **Partially Implemented:** aggregate open SL risk and projected new-order risk are estimated in account currency for matching Magic Number positions. Currency exposure, correlation, concentration and other EA/manual exposure remain unimplemented.
- **Source Implemented / CI Source Tested:** shared fail-closed pause and two-click/10-second close confirmation for this Magic Number on the current chart symbol. Broker-side emergency liquidation is not provided.

### P1 — Portfolio and observability
- **Partially Implemented:** local CSV audit captures order intents/results, deal events, risk locks, pause changes and SL modifications. It is not cryptographically immutable, does not upload, and does not yet provide a complete reconciled lifecycle ledger.
- **Not Implemented:** cross-Magic / manual-trade portfolio supervisor with currency exposure, correlated exposure and concentration caps.
- **Not Implemented:** local daily/weekly reports that reconcile realized/unrealized PnL, commission, swap and fees across all account positions.

### P1 — Strategy validation
- **Source Implemented / CI Source Tested:** offline Strategy Arena compares normalized closed-trade CSVs on net expectancy, R multiples, profit factor, realized drawdown, fifth-percentile R and sample size. It cannot auto-promote or execute strategies.
- **Not Implemented:** automatic MT5 history export/reconciliation into the Arena input schema.
- **Not Implemented:** complete walk-forward/frozen-holdout orchestration, multiple-testing correction and slippage/latency modeling. These remain mandatory before strategy selection.

### P2 — Optional intelligence
- **Design Specified / Not Connected:** news/calendar adapter only after a permitted, verified source is selected.
- **Design Specified / Not Connected:** fact/interpretation/forecast/rumor separation and council outputs with source IDs, timestamps, data quality, bull/base/bear cases, invalidation, confidence calibration and NO-TRADE.
- AI remains advisory and cannot bypass the EA risk engine or independently enable live trading.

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
