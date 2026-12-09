# MGX MT5 Order Lifecycle — Demo-First Design Contract

**Status:** DESIGN ONLY — not implemented as a complete state machine  
**Target:** `mt5/Experts/MGX_Risk_Manager.mq5`  
**Execution posture:** Research-only / fail-closed. No execution unlock is authorized by this document.

## 1. Scope lock

Until the EA has been compiled in MetaEditor, passed the defined Strategy Tester suite, and completed an evidence-backed demo run, work is restricted to:

1. Correctness and safety of `MGX_Risk_Manager.mq5`.
2. Build reproducibility and evidence capture.
3. Order lifecycle, risk admission, audit trail, and demo validation.
4. Small documentation/housekeeping changes that do not expand trading scope.

Do not add or expand MIEDS, GFIMAC, OMNIBRAIN, new signal engines, asset universes, or research councils during this gate. Python research and currency-exposure modules remain advisory/offline and must not be described as EA-enforced controls.

## 2. Current source facts (not target-state claims)

The current source already has several safety mechanisms:

- Compile-time execution lock: `MGX_EXECUTION_BUILD_ENABLED=false`.
- Independent default-off inputs: `InpStartEnabled=false` and `InpAllowNewEntries=false`.
- A durable pre-send intent timestamp and a short broker comment correlation token.
- A persistent unknown-outcome latch for `DONE_PARTIAL`, `PLACED`, and unclassified outcomes; no automatic retry.
- Startup evidence search across active orders, positions, historical orders, and deals, matching token, symbol, and Magic Number.
- A match is logged as evidence; it does not automatically clear the latch. No match is inconclusive.
- Account-wide open stop-risk admission, with fail-closed handling for positions whose risk cannot be calculated.
- Total-position count and daily-trade count remain Magic-scoped. Do not claim these count limits cover manual trades or other EAs.
- Cost-aware sizing requires manually verified broker/symbol/account assumptions; unverified assumptions block entries.

These mechanisms are useful safeguards but **do not yet constitute a complete durable order lifecycle state machine**. In particular, the current latch is a coarse unresolved-outcome lock, not a per-intent journal with complete partial-fill, cancellation, modification, and closure transitions.

## 3. Required per-intent identity and journal

Each logical entry attempt must have one immutable `intent_id`, generated before any broker request. It must not be reused for a different signal or request.

Recommended identity fields:

- Schema version and monotonically increasing journal sequence.
- Intent ID and correlation token.
- Account login and broker server identity.
- Symbol, timeframe, signal-bar timestamp, direction, Magic Number.
- Requested volume, normalized volume, requested price policy, SL and TP.
- Cost-assumption profile/version and risk estimate used for admission.
- Creation timestamp and software/build identifier.
- Every subsequent event: local timestamp, event type, broker retcode, order/deal/position identifiers, observed volume, price, and evidence source.

The journal is append-only. A new state is a new event; do not overwrite history. Each record must be validated on read. A missing file, malformed record, unsupported schema, invalid sequence, account/server mismatch, failed write/flush, or unverifiable tail must set the execution state unhealthy and block new entries.

Use a documented integrity mechanism (record checksum/hash chain) to detect accidental corruption. A local hash chain is tamper-evident only; it is not protection against a local administrator who can replace both journal and local state. Do not claim anti-rollback security without an independent trusted anchor.

Before calling the broker, persist and flush the `INTENT_RECORDED` event. If that cannot be confirmed, do not submit the request. After the call, persist the observed result immediately. If result persistence fails, latch the account/EA into an unresolved state and require operator review.

## 4. State model and permitted transitions

States are per intent. The journal event is authoritative locally; broker orders/deals/positions are external evidence and may arrive late.

| State | Meaning | New request permitted? |
|---|---|---|
| `INTENT_RECORDED` | Immutable intent safely persisted; broker call not yet proven attempted | No duplicate for this intent |
| `SUBMISSION_UNKNOWN` | Call may have reached broker, but outcome is not definitive or result persistence failed | No |
| `ACCEPTED_WORKING` | Broker confirms an active order with remaining volume | No duplicate; monitor order |
| `PARTIALLY_FILLED` | One or more deals exist, with residual order volume or unresolved remainder | No duplicate; monitor and reconcile |
| `FILLED` | Confirmed cumulative fills equal requested volume (within broker volume precision) | No duplicate |
| `REJECTED_FINAL` | Explicit, allow-listed definitive rejection with no broker-side order/deal evidence | A new, separately approved intent may be considered |
| `CANCEL_PENDING` | Cancellation requested; broker terminal status not yet confirmed | No |
| `CANCELLED_PARTIAL` | Broker confirms cancellation; some volume filled and remainder cancelled | No duplicate; manage filled exposure |
| `CANCELLED_ZERO` | Broker confirms cancellation and no fill | A new intent may be considered after risk re-check |
| `RECONCILIATION_MATCHED` | Exact broker evidence linked to this intent; operator review still required | No automatic retry or unlock |
| `CLOSED` | All filled exposure attributable to the intent is confirmed closed and no working residual order remains | Intent terminal |
| `CONFLICT` | Multiple, contradictory, incomplete, or mismatched evidence | No |
| `LOCKED_CORRUPT` | Journal/state integrity or persistence failure | No |

Allowed transition outline:

- `INTENT_RECORDED → ACCEPTED_WORKING / PARTIALLY_FILLED / FILLED / REJECTED_FINAL / SUBMISSION_UNKNOWN`
- `ACCEPTED_WORKING → PARTIALLY_FILLED / FILLED / CANCEL_PENDING / SUBMISSION_UNKNOWN / CONFLICT`
- `PARTIALLY_FILLED → FILLED / CANCEL_PENDING / CANCELLED_PARTIAL / SUBMISSION_UNKNOWN / CONFLICT`
- `CANCEL_PENDING → CANCELLED_ZERO / CANCELLED_PARTIAL / FILLED / SUBMISSION_UNKNOWN / CONFLICT`
- `SUBMISSION_UNKNOWN → RECONCILIATION_MATCHED / REJECTED_FINAL only with authoritative evidence / CONFLICT`
- `RECONCILIATION_MATCHED → CLOSED` only after operator review and verified terminal broker state; never clear a lock merely because a matching comment exists.
- `FILLED / CANCELLED_PARTIAL → CLOSED` only after all linked exposure is confirmed closed and no active residual order exists.

Any unlisted transition is invalid and must fail closed. A broker-side partial fill is exposure, not a rejection. A timeout, disconnect, process crash, generic `false` return, or unrecognized retcode is not proof of rejection.

## 5. Submission protocol

1. Recheck all permissions, terminal/account connectivity, quote validity, risk limits, cost assumptions, and existing unresolved intents.
2. Build immutable intent ID and correlation token. Include enough entropy/uniqueness to prevent same-bar collisions; do not rely only on a timestamp if repeated attempts can occur within the same bar.
3. Append and flush `INTENT_RECORDED`.
4. Immediately before broker submission, repeat the final permission and risk gate.
5. Call the broker exactly once for this intent.
6. Capture the full request/result, including return boolean, retcode, description, order ticket, deal ticket, requested volume, confirmed volume, and price.
7. Classify only explicit allow-listed rejection codes as `REJECTED_FINAL`. All ambiguous results become `SUBMISSION_UNKNOWN`.
8. Persist the result event. If persistence fails, block further entries and require reconciliation.
9. Never auto-resubmit an intent in any uncertain or nonterminal state. A later new intent requires a fresh signal, fresh risk admission, and proof that the prior intent is terminal.

## 6. Restart and reconciliation protocol

At initialization, before evaluating any signal:

1. Verify account login/server identity, EA Magic Number, journal schema, sequence continuity, integrity chain, and last committed record.
2. Load all nonterminal intents. Any unresolved, corrupt, or mismatched record blocks new entries.
3. For each unresolved intent, query active orders, current positions, historical orders, and historical deals over a conservative time window.
4. Match using the strongest available evidence: account/server, correlation token/comment, symbol, Magic Number, direction, order/deal linkage, volume, and time. Broker comment rewriting/truncation must be treated as a known limitation.
5. Classify evidence:
   - Exactly one consistent broker-side chain: append `RECONCILIATION_MATCHED`; retain lock pending operator review unless a safe, deterministic terminal state is proven.
   - No match: remain `SUBMISSION_UNKNOWN`; absence of evidence is not proof that no order was accepted.
   - More than one match or conflicting identifiers/volumes: `CONFLICT`; retain lock.
   - History unavailable, incomplete, or delayed: remain unresolved and retry only the read-only reconciliation query later.
6. Do not resend, cancel, close, modify, or otherwise mutate broker orders automatically during reconciliation.
7. Operator resolution must record who/when, evidence inspected, broker ticket/deal IDs, decision, and reason. Lock removal requires an explicit reviewed transition and a fresh risk/permission check.

The reconciliation search must cover all broker-side objects relevant to the intent. A local comment match alone is insufficient to establish fill quantity, remaining order volume, or closure.

## 7. Risk and account-scope contract

- Open stop-risk admission must include all account positions, including manual trades and other EAs. A position with missing/invalid SL or an uncalculable loss must block new entries.
- `InpMaxTotalPositions` and daily trade count are Magic-scoped in the current implementation. UI, README, and reports must say so.
- Cost-adjusted sizing must include adverse entry and stop slippage, round-turn commission/fees, and a conservative swap reserve using manually verified assumptions for the exact broker, account currency, and symbol.
- If any required cost input is unverified, unavailable, stale, invalid, or inconsistent, new entries remain blocked.
- Python currency exposure/concentration outputs are advisory until a separately reviewed, validated local snapshot contract is implemented in MQL5. Do not claim the EA enforces those controls today.

## 8. Required test matrix before any execution unlock

### A. Source/unit/CI tests

- Every legal state transition accepted; every illegal transition rejected.
- Duplicate intent ID rejected; same-bar distinct attempts cannot collide.
- Journal append, flush, readback, checksum, schema migration, truncation, malformed tail, sequence gap, and disk-full/write-failure behavior.
- Crash simulation after each boundary: before intent write, after intent flush, during broker call, after broker response but before journal update, and after journal update.
- Definitive rejection allow-list tests; unknown retcode tests; boolean/retcode disagreement tests.
- Partial fill with residual order; multiple partial deals; fill after cancel request; cancel rejected; late deal/history arrival.
- Reconciliation exact match, no match, duplicate match, mismatched symbol/Magic/account/server/token, rewritten comments, unavailable history, delayed history, and broker ticket linkage.
- Restart with each nonterminal state; restart with corrupted journal; account/server changed; terminal Global Variables deleted or stale.
- No path from unknown/conflict/corrupt state to a new broker submission.
- Verify default-off compile/runtime execution gates remain unchanged.

### B. MetaEditor compile evidence

On the target Windows installation, record:
- MetaEditor version/build and terminal build.
- Exact source commit SHA.
- Compiler output log with zero errors and reviewed warnings.
- EX5 file SHA-256 and file size.
- Reproducible source/build identity; do not substitute Python source checks for MQL5 compilation.

### C. Strategy Tester

- Hedging account model and target broker symbol specifications.
- Multiple symbols and relevant timeframes.
- Realistic variable spread, commission, swap, and slippage assumptions from broker specifications.
- Normal market, gap, spread expansion, rollover, market closure, invalid quote, missing history, and insufficient margin.
- Out-of-sample window never used for parameter selection.
- CSV event log reconciled to tester order/deal/position history.
- No profitability claim without a pre-registered trade-count floor, maximum drawdown threshold, net-of-cost expectancy criteria, and out-of-sample stability criteria.

### D. Broker demo soak

Run several consecutive days on a hedging demo account with new entries still disabled for the first observation pass, then only a separately reviewed demo-only build if all prior gates pass. Capture evidence for:
- Startup/restart and terminal restart.
- Network disconnect/reconnect and trade-server busy/timeouts.
- Partial fill, pending order, cancellation, and late history updates where the broker/test environment can reproduce them.
- Rollover, spread expansion, stop-loss execution, stop modification, and manual intervention.
- Journal/CSV versus broker order, deal, and position history, including commission and swap.
- No duplicate submission after any ambiguous outcome.

Demo testing must not be represented as production verification or proof of profitability.

## 9. Release gates

| Gate | Required evidence | Current status |
|---|---|---|
| G0 Scope lock | No research-engine expansion during demo gate | Adopted as project policy; enforce in PR review |
| G1 Source CI | Exact-head automated tests green | Achieved for current main; does not compile MQL5 |
| G2 Order lifecycle | Per-intent durable state machine and crash/restart tests | Not implemented as complete state machine |
| G3 MetaEditor | Build/version, zero-error compile log, EX5 SHA-256 | Not run |
| G4 Strategy Tester | Multi-symbol, realistic costs, out-of-sample report | Not run |
| G5 Demo soak | Multi-day broker evidence and restart/fault tests | Not run |
| G6 Reconciliation audit | CSV/journal matched against broker history | Not run |
| G7 Release review | Independent risk review and explicit demo-only authorization | Not approved |

## 10. Non-negotiable safety conditions

- Keep `MGX_EXECUTION_BUILD_ENABLED=false`, `InpStartEnabled=false`, and `InpAllowNewEntries=false` unchanged throughout design, CI, and compile validation.
- No live account connection, live order, broker credential, paid data service, hosting, VPS, or recurring cost is authorized.
- No execution unlock follows automatically from passing CI, compiling, or completing a Strategy Tester run.
- A demo-only execution build, if ever proposed, requires a separate explicit review/approval and must preserve hard separation from live execution.
- Never claim production readiness, 24/7 operation, or profitability without independent evidence.
