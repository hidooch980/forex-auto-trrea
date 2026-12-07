# MGX MT5 EA — 100% Completion Tracker

**Status date:** 2026-12-07  
**Baseline main commit:** `713960545888970956c8095ee4d47d54c34ed0a3`  
**Operating boundary:** GitHub source/CI plus a locally operated MetaTrader 5 terminal. No VPS, hosted API, external database, paid runtime, or always-on cloud service.

## Completion is evidence-based

A green Python/source-contract workflow is not a MetaEditor compile, a Strategy Tester result, a broker-demo execution, or a production verification. This tracker deliberately separates repository engineering from terminal-dependent acceptance. No percentage is awarded for a test that has not actually run.

## Verified on the baseline commit

- GitHub Actions **MGX MT5 EA Source Validation**: success on main commit `713960545888970956c8095ee4d47d54c34ed0a3`.
- GitHub Actions **Python checks**: success on the same main commit.
- Source includes `MGX_Risk_Manager.mq5`, read-only `MGX_TITAN_FX_Collector.mq5`, risk-state initializer and drawdown-lock reset script.
- New-entry inputs default to false and compile-time `MGX_EXECUTION_BUILD_ENABLED` is false. Stage A cannot submit or manage broker orders.
- Account mode is restricted to retail hedging; netting/exchange modes fail initialization.
- Risk state is account/server/currency/Magic-scoped, uses local persistence and fail-closed handling for missing/corrupt state. The current checksum is not cryptographic authentication and does not prevent deliberate tampering or rollback.
- Collector is local/read-only and validates its expected CSV header before appending.
- Risk/permission/volume/price inputs have source-contract coverage for invalid and non-finite values.

## Work remaining before repository engineering can be called complete

### P0 — Execution correctness and recovery
- Implement a broker-request lifecycle state machine: intent, submitted, accepted, partially filled, rejected, uncertain, reconciled, closed.
- Reconcile uncertain outcomes against active orders, positions, deals and history before any retry; persist identifiers and outcomes across restart.
- Define and test policy for partial fills, requotes, timeout, disconnect between send and response, and order accepted but response lost.
- Verify initial-risk baseline creation/recovery for every supported deal event sequence.
- Review stop/target normalization, stops/freeze levels, fill modes and trade retcodes against actual terminal behavior.

### P0 — Risk model completeness
- Decide whether account-wide risk includes manual positions and other Magic Numbers. Current risk aggregation is scoped to the EA Magic Number and one terminal; do not describe it as whole-account protection.
- Implement currency exposure, correlation and concentration caps, or explicitly exclude them from the product's claimed scope.
- Include realistic transaction costs in projected risk: commission, fees, swap and slippage assumptions. If a cost cannot be estimated safely, disclose the boundary and fail closed where required.
- Add a portfolio-level policy for unprotected positions, missing stops and externally modified positions.
- Preserve daily and lifetime drawdown latches through rollover, restart, backup/restore and terminal migration.

### P0 — State integrity
- Replace the non-cryptographic checksum with a versioned integrity format. An unkeyed hash only detects accidental corruption; it does not authenticate data.
- Specify the threat boundary for local key storage and the limits of any HMAC if the same local operator can access both data and key.
- Define anti-rollback guarantees. A fully offline local file cannot prove freshness against an attacker who can restore both the file and all local state; use an independent trusted monotonic anchor or explicitly mark this threat as out of scope.
- Test file locking, flush/rename semantics, disk-full, read-only filesystem, truncation, malformed fields, crash during write and concurrent chart access on supported MT5/OS builds.

### P1 — Portfolio and observability
- Complete an append-only, reconciled lifecycle ledger with request/order/deal/position identifiers and explicit gaps.
- Prevent multi-chart log collisions and make account/scope boundaries explicit without exposing account identifiers in public artifacts.
- Add daily/weekly reports reconciled against broker history, including realized/unrealized PnL, commissions, fees and swap.
- Add a documented backup/restore and terminal migration procedure.

### P1 — Strategy validation
- Define a frozen baseline strategy specification and parameter governance.
- Import and reconcile real MT5 history into the Strategy Arena schema.
- Run walk-forward and frozen out-of-sample evaluation, multiple-testing correction, spread/commission/swap/slippage modelling and latency sensitivity.
- Require minimum sample size and stability thresholds; do not auto-promote a strategy or claim profitability from in-sample results.

## Required terminal evidence

| Gate | Required evidence | Current status |
|---|---|---|
| G2 — MetaEditor compile | Exact source commit, MetaEditor build, zero compiler errors, warnings reviewed, EX5 hashes and logs | Not run / not evidenced |
| G3 — Strategy Tester | Deterministic reports for normal and adversarial scenarios, exact inputs and data range | Not run / not evidenced |
| G4 — Broker demo | Hedging account, supported symbols, partial fills, rejects, disconnects, restart, rollover, stop/freeze behavior | Not run / not evidenced |
| G5 — Independent audit | Risk model, state integrity, permissions, order reconciliation, emergency controls | Not run / not evidenced |
| G6 — Release package | Source and EX5 tied to same commit/version, checksums, installation and rollback instructions | Not run / not evidenced |
| G7 — Live enablement | Separate explicit approval after all previous gates | Disabled; not authorized |

## Acceptance matrix

Repository engineering reaches 100% only when:
1. Every P0 item is implemented or explicitly excluded by a signed product-scope decision, with tests for the chosen behavior.
2. Every source module has positive, negative, boundary and failure-path tests.
3. CI is green on the exact merge commit.
4. Static checks do not substitute for MQL5 compiler or terminal evidence.
5. Every known limitation is documented and reflected in the EA's UI and operating instructions.
6. No unsafe remote endpoint, account-data egress, hidden live execution path, martingale/grid recovery, or unreviewed deployment path is present.

Operational readiness reaches 100% only after G2–G6 have actual evidence. Live enablement remains a separate user-controlled decision and is never part of automatic completion.

## Current release decision

**NOT READY for demo acceptance or live trading.** Source/CI quality has improved, but order-state reconciliation, full portfolio-risk scope, stronger state integrity, MetaEditor compilation, Strategy Tester evidence, broker-demo evidence and independent review remain outstanding.

Do not publish an EX5, describe the EA as production-ready, enable live execution, or claim profitability until the corresponding evidence exists.
