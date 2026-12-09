# MGX Demo Readiness Audit — 2026-12-09

## Current evidence update — 2026-12-09

This is a supporting audit note. The sole authoritative G0–G7 score and current tracker is `mt5/docs/DEMO_FIRST_COMPLETION_TRACKER.md`.

- PR #189 remains open, Draft and unmerged. Base `main`: `328689e34e9f08a0a7cd5634d835623264a082a0`. Current PR branch is `mgx/mql5-durable-intent-journal`; latest source/test commit audited: `28e6440f5e4076d7ad13239bc01240e5afc0b85c`. Subsequent commits `c7ac046c3b966002d65f2f02ca0d262933da9b5b`, `e8f2b00461b4d21a0368c0f868b9efec1337b793`, `831515f5daf362dd20aba2cf82c16b77d4b3b90d` and `68d977fea5a2c553051474847c8445fbccbe0f88` are documentation-only; latest PR HEAD is `68d977fea5a2c553051474847c8445fbccbe0f88`.
- Four workflows passed on source/test commit `28e6440`: Python checks `48271162598`, MT5 EA source validation `48271162227`, Broker Intelligence `48271162665`, Registry `48271162408`. Python reported 33 suites / 1,674 cases: 1,673 passed, zero unexpected failures, one expected failure for valid-tail deletion without an independent monotonic anchor. These runs are CI/source evidence, not MetaEditor or MT5 terminal evidence. A subsequent documentation-only commit triggered a Python checks run; its final result must be checked on the current PR head before claiming current-head CI is green.
- Source-level protections now include intent/outcome per-record SHA-256 chaining, Deal-ledger idempotency/hash chaining, cumulative partial-fill reconstruction, residual-order cancellation with durable `CANCEL_PENDING` and broker-history-confirmed `CANCELLED_PARTIAL`, unique `DEAL_POSITION_ID` correlation for manual/external exits, and conservative Hedging close proof. All remain uncompiled and broker-unverified.
- Missed cancellation confirmation across restart remains fail-closed and requires manual reconciliation. The local journals have no independent monotonic anti-rollback anchor; valid suffix deletion and whole-file rollback/replacement remain undetectable.
- G0 PASS; G1 PASS on the tested source/test checkpoint; G2 NOT RUN; G3 NOT RUN; G4 NOT RUN; G5 PARTIAL / NOT ACCEPTED; G6 NOT RUN; G7 DISABLED / NOT AUTHORIZED. Demo score remains 2.5/7 = 35.7%. G7 is excluded. No terminal evidence or independent audit acceptance exists.
- Execution locks remain false: `MGX_EXECUTION_BUILD_ENABLED=false`, `InpStartEnabled=false`, `InpAllowNewEntries=false`. Netting/Exchange remains rejected. No demo/live order was submitted.
- PR #189 must remain Draft and unmerged. No Windows MetaEditor/MT5 terminal or broker account was available in this work session.


**Status: NOT DEMO-VALIDATED. This is an evidence-based snapshot, not a claim of operational readiness.**

## Audited refs

- Main/base commit for PR #189: `328689e34e9f08a0a7cd5634d835623264a082a0`.
- PR #189 branch: `mgx/mql5-durable-intent-journal`.
- Audited EA source-code head: `df052a4e06283302eb90d4adc0083e68c102120f` (the subsequent commits in this audit window updated evidence docs and test assertions, not EA source).
- PR #189 remains Draft and unmerged.
- Four GitHub Actions runs on evidence snapshot `f5a779f5c381958921cd405e34208c1d3db41c` completed successfully:
  - Python checks: run 48208540029 (latest PR head) — PASS.
  - MT5 EA source validation: run 48208540165 — PASS.
  - Broker intelligence tests: run 48208540206 — PASS.
  - Registry tests: run 48208540007 — PASS.
- The full Python workflow includes the durable order lifecycle lock-contract tests. The immediately preceding head had one test-selector error (`RefreshLock` signature mismatch); this was corrected in commit `df052a4`, and the rerun passed. These are CI/source-contract tests, not MetaEditor or terminal tests. A later source-validation run found stale hard-coded evidence IDs in the tracker test; the assertions were corrected to the verified base/run IDs. The subsequent CI rerun must pass before the updated branch snapshot is marked green.

## Gate accounting

There are eight gates in the tracker, G0 through G7. The demo-readiness score uses G0 through G6 only; G7 is separate live-enablement authorization and is intentionally excluded.

| Gate | State | Credit |
|---|---|---:|
| G0 — source freeze/review | PASS for reviewed PR/base scope | 1.0 |
| G1 — automated tests | PASS on PR head above | 1.0 |
| G2 — MetaEditor compile | NOT RUN | 0 |
| G3 — Strategy Tester | NOT RUN | 0 |
| G4 — supervised broker demo | NOT RUN | 0 |
| G5 — order lifecycle/account risk | PARTIAL source implementation; no terminal evidence | 0.5 |
| G6 — independent audit/provenance | NOT RUN | 0 |
| **Total G0–G6** | **2.5 / 7** | **35.7% indicative** |
| G7 — live enablement | DISABLED; separate explicit approval required | excluded |

The 35.7% figure is a gate-weighted planning estimate, not a repository-wide completion percentage and not a formal production-readiness score.

## Verified implementation on PR #189

- MQL5 local append-only CSV journal records an intent before the EA's broker submission call.
- Broker outcomes include filled, partial, accepted/working, definitive rejection and unknown submission.
- Startup validates sequence and account/server/symbol/timeframe/Magic identity.
- Unresolved or corrupt journal states fail closed; no automatic retry/unlock is intended.
- Compile and packaging scripts include the MQL5 header.
- Execution remains locked: `MGX_EXECUTION_BUILD_ENABLED=false`, `InpStartEnabled=false`, `InpAllowNewEntries=false`.

## Latest code-level correction

- `IsTerminal()` no longer treats `FILLED` as terminal; a fill does not prove that the resulting position is closed. The unresolved lock remains until a valid close transition or conflict.
- Added source-contract tests that assert this lock behavior and verify that the EA execution flags remain disabled.
- Fixed a test selector typo discovered by CI; all four PR workflows passed on evidence snapshot `f5a779f`.

## Blocking findings

1. **No cryptographic journal chain or anti-rollback anchor.** Sequence numbers and identity checks do not prove record integrity against deliberate rewriting or truncation to an older valid prefix.
2. **Historical blocker — superseded by later source-level lifecycle hardening below and in the current evidence update.** Deal-to-position mapping, durable fill aggregation, duplicate-deal protection and a conservative close proof were added at source level; they remain uncompiled and broker-unverified.
3. **Terminal behavior is unverified.** File flush/durability, CSV parsing under interrupted writes, broker comment behavior and history availability require target-terminal tests.
4. **No MQL5 compiler evidence.** The CI source-contract job packages source; it does not compile the EA or include with MetaEditor.
5. **No Strategy Tester or broker demo evidence.** No profitability or broker compatibility claim is justified.
6. **Independent review is outstanding.** CI passing is not an independent security/risk audit.

## Required next actions

1. Implement and test a versioned integrity scheme for the journal, including canonical record serialization, SHA-256 chain validation, strict truncation/corruption handling and an independently stored monotonic checkpoint. If a trustworthy anti-rollback anchor cannot be provided locally, document the residual limitation and keep the system fail-closed.
2. Complete deal-to-position lifecycle: persist every deal ticket and `DEAL_POSITION_ID`, aggregate partial fills, detect duplicate deal tickets, reconcile active positions/orders and only record CLOSED when no residual position or pending order remains for the intent.
3. Add deterministic tests for interrupted rows, altered fields, removed tail records, reordered/duplicated records, account/server mismatch, partial fills, close-by, partial closes, history unavailable and restart recovery.
4. Run MetaEditor compile on Windows and preserve compiler logs, warnings, EX5 hashes and source provenance.
5. Run locked-build Strategy Tester scenarios, then separately approved DEMO-ONLY fault-injection and supervised forward tests.
6. Obtain independent review. Keep PR #189 Draft until source findings and all available CI checks are addressed; keep all execution flags disabled.

## Environment boundary

GitHub CI can complete source-level checks, tests, packaging and documentation. It cannot provide the user's Windows MetaEditor, local MT5 terminal, broker demo account, terminal logs or broker history. Those evidence gates cannot be truthfully marked complete from GitHub alone.

## Progress reporting policy

Keep these metrics separate:
- Offline research-stack progress: last historical figure 83% (2026-12-05); not re-audited by this snapshot.
- Operational readiness: last historical figure 12% (2026-12-05); not upgraded without terminal evidence.
- Demo gate progress: 35.7% indicative using the explicit G0–G6 weights above.


## Follow-up hardening — 2026-12-09

**Source commit:** `441643f6c7b24c98988965c2220957a9910c6228`  
**Test commit / PR head before this audit refresh:** `bd9dca7323406e1ac811ef55693acc00ad9d3fc1`

Implemented in the EA:
- Terminal-local Deal evidence ledger keyed by account, Magic Number and symbol, shared across chart timeframes.
- Stores Deal ticket, order ticket, `DEAL_POSITION_ID`, entry type, volume, symbol, Magic, comments, resolved intent ID and event time.
- Exact duplicate Deal notifications are idempotent; conflicting duplicates and malformed/tampered ledger rows fail closed.
- SHA-256 hash chain with sequence and previous-hash verification, starting from `GENESIS`.
- Correlation by deal comment with historical order-comment fallback.
- Unmapped Deal records are retained as evidence but mark runtime state unhealthy; they do not release an unresolved intent.

Latest PR-head CI passed:
- Python checks: run 48251408330 — PASS.
- MT5 source validation: run 48251408220 — PASS.
- Broker intelligence: run 48251408256 — PASS.
- Registry: run 48251408269 — PASS.

Residual blockers:
- Historical finding — superseded by later source-level lifecycle work: cumulative partial-fill state reconstruction and Hedging close proof are implemented in source. Netting/Exchange remains rejected; runtime behavior still requires MT5 validation.
- No automatic `CLOSED` transition is added. A safe close proof must establish that the exact position identifier is absent and that no residual active order or exposure remains; broker history consistency and multi-intent/netting cases still need a separately reviewed implementation and tests.
- The local SHA-256 chain has no independent monotonic anchor; full-file rollback/replacement remains possible.
- No MetaEditor compile, EX5 hash, Strategy Tester, broker demo or independent terminal audit evidence exists.
- Execution remains disabled. G5 remains PARTIAL and demo readiness remains 35.7% (2.5/7); no terminal gate credit is awarded for CI/source changes.


## Evidence snapshot correction — 2026-12-09

The gate ledger and demo percentage are maintained only in `mt5/docs/DEMO_FIRST_COMPLETION_TRACKER.md`. This audit is supporting evidence, not a second source of gate scoring. Earlier commit/run snapshots above are historical and must not be interpreted as the current PR head.

At this audit refresh, `main` is `328689e34e9f08a0a7cd5634d835623264a082a0`; PR #189 is open and Draft on `mgx/mql5-durable-intent-journal`, head `ac0a2ac682a9edac47207502e80d89cdf03e1915`. Five current-head GitHub check runs completed successfully (tests, source-validation, broker-intelligence-tests, registry-tests, tests). They do not prove MetaEditor compilation, Strategy Tester behavior, or broker demo execution.

Historical snapshot — superseded by the current evidence update at the top of this audit. The intent/outcome journal subsequently gained per-record SHA-256 chaining. Residual-order cancellation and unique manual/external close correlation were added at source level. Neither local chain has an independent anti-rollback anchor. All lifecycle changes remain source-only pending terminal validation.


## Supporting audit addendum — intent journal SHA-256 chain

- On PR #189 source commit `efabe59227b9cc21432fb9295fa822d24fade375`, the MQL5 intent/outcome journal gained per-record SHA-256 chaining, previous-hash linkage and startup recomputation over all persisted fields. A subsequent test commit updated a pre-existing source-contract assertion to check identity/hash semantics.
- This improves tamper detection for altered fields, reordered records, malformed/incomplete rows and interior chain breaks. It does **not** detect removal of a valid trailing suffix or whole-file rollback/replacement because no independent monotonic trust anchor is available under the local-only/no-host constraint.
- The reference-model behavioral test suite includes an expected-failure case for valid-tail deletion, documenting the known gap. A later 12-case lifecycle checkpoint added close-by (`OUT_BY`), partial-close reconciliation, unavailable-history and pending/live-position guards. The MQL5 code remains uncompiled.
- Tracker remains the sole authoritative G0–G7 score source. Current score remains 2.5/7 = 35.7%; no terminal evidence has been added. Current PR HEAD at addendum time is `b57f75b6af9f86ed01616e22c2c823c039f3350d` (documentation snapshot; do not treat as compiled/tested code).


## Supporting audit addendum — cancellation and position-ID correlation

- Source/test checkpoint `6c9288f7c69a37ca8af525cef49ffb1cae3b7cfb` passed four workflows: Python `48270445165`, MT5 source validation `48270444994`, Broker Intelligence `48270444880`, Registry `48270444835`.
- Python CI ran 1,674 test cases across 33 suites: 1,673 pass, zero unexpected failures, one expected failure (valid-tail deletion with no independent anchor). The dedicated order-journal behavioral module contains 12 tests, including close-by OUT_BY, partial-close reconciliation, unavailable history, pending-order/live-position guards and restart recovery.
- EA source now retains order tickets, writes CANCEL_PENDING before requesting deletion of a partial-fill residual, and only records CANCELLED_PARTIAL after broker history reports ORDER_STATE_CANCELED. Duplicate cancellation notifications are ignored. This is not yet terminal-validated; missed cancellation events across restart remain locked for manual reconciliation.
- Manual/external close Deals can be correlated by unique DEAL_POSITION_ID using the validated local Deal ledger. Ambiguous/corrupt/multi-intent mapping fails closed. Hedging-only close proof remains required before CLOSED.
- No independent monotonic anchor exists. The valid-tail deletion test is an expected failure by design and the limitation remains open.
- Tracker remains the sole authoritative G0–G7 score source. Demo score remains 2.5/7 = 35.7%. G2 MetaEditor, G3 Strategy Tester, G4 supervised demo and G6 independent audit are still not run. No Windows MT5 terminal evidence is available.
- Current source/test checkpoint has no MetaEditor compiler evidence; the source-validation workflow is not a compiler. Execution remains disabled and PR #189 remains Draft/unmerged.
