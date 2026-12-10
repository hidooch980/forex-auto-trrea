# MGX single-core architecture audit

Audit baseline: PR #245 head `da19d06a108e083d837d76044660bd1d26a9e22a` (stacked on PR #200).
Status: findings only; no MQL5 source, execution behavior, broker integration, or runtime permissions changed by this audit.

## Owner-approved architectural invariant

MGX is one logical system with exactly one central authority for orchestration, analysis aggregation, decision state, risk governance, account state, order lifecycle, evidence, and reporting.

All engines, agents, councils, departments, scanners, research packages, risk guards, and account profiles are subordinate capabilities inside that one MGX system. They may return typed proposals or vetoes, but they do not own an independent decision loop or execution authority. The EA consumes only the canonical command produced by the MGX central orchestrator after it has consumed and reconciled the internal engines' and agents' outputs; the EA does not connect to agents or engines directly.

The MT5 EA is a subordinate execution adapter only. It must use MGX's internal engines and agents indirectly through the central orchestrator's canonical decision and command. It must not create signals, choose strategies, determine direction, entry, stop loss, take profit, size, or independently manage the order lifecycle. It may enforce local fail-closed safety constraints and reject invalid MGX commands. MGX remains the sole decision and lifecycle authority.

No order execution is authorized by this document. The existing execution locks remain closed.

## Evidence-based findings at the audit baseline

### 1. EA is not yet a subordinate execution-only adapter

File: `mt5/Experts/MGX_Risk_Manager.mq5`

- The EA owns indicator handles for EMA, RSI, and ATR.
- `GetSignal()` computes BUY/SELL conditions locally (around lines 1346–1361).
- `OnTick()` invokes `GetSignal()` and then calls `PlaceEntry(true/false, atr)` (around lines 2158–2175).
- The EA contains `CTrade` and broker order submission calls `trade.Buy()` / `trade.Sell()` inside its local entry path (around lines 1661–1663).
- The source also contains local position management and `trade.PositionModify()`.
- The compile-time execution flag is false and both new-entry input gates default false. These locks prevent the dormant path from being enabled in this source configuration, but do not make the EA architecturally subordinate.

Required disposition: remove EA-owned signal/strategy/entry/SL/TP decision logic from the eventual execution adapter and replace it with a strict MGX command consumer. Preserve independent local safety rejection. Do not modify the Risk Manager source until the owner-approved source-version synchronization decision is resolved.

### 2. MGX has useful local components, but a single runtime orchestrator is not proven

- The former 16 top-level packages have been moved under `mgx/<package>/`; this is namespace consolidation, not proof that all capabilities are orchestrated by one central runtime.
- `mgx_system.toml` inventories many components independently and marks execution paths disabled.
- `mgx/phase2_journal_bridge.py` records typed service outputs; it does not run services or approve decisions.
- `mgx/phase3_runtime.py` is a local append-only SQLite research/evidence journal, not an identity provider, authenticated command authority, remote service, broker adapter, or execution service.
- `actor_ref` is caller-supplied attribution and is not proof of identity or approval.

Required disposition: establish one MGX orchestration boundary and explicit capability registration, typed input/output contracts, shared decision context, provenance, risk/compliance veto, and owner-approval state. Packages remain internal capabilities, not independent systems.

### 3. MT5-to-MGX evidence loop is incomplete

Documented and source-checked gaps:

- Quote CSV and closed-OHLC CSV have local Python importers into the MGX research journal.
- No Python importer was found for the EA risk-state snapshot, audit CSV, deal-evidence CSV, or MQL5 order-lifecycle CSV.
- `mgx/order_lifecycle.py` is a separate offline JSONL reference journal; it is not wire-compatible with `mt5/Include/MGX_Order_Lifecycle.mqh`.
- The current Phase 2 bridge accepts typed Python dataclass results and is not an MT5 CSV reader.

Required disposition: define one versioned MGX↔EA protocol and a complete evidence/reconciliation path. Do not treat a CSV file, boolean flag, or research output as an execution permit.

### 4. Branch synchronization remains a prerequisite

At the last live GitHub check:
- PR #200 head: `8cd22eb2c7a3d81ddc3d39995dd7b45406f3c3ff`.
- PR #245 head: `c1bf234742ebe7a56fd8745f22363a1e95fb0ae2`.
- Comparing PR #200 head to PR #245 head returned `diverged`, 26 commits ahead and 15 behind.
- The Risk Manager file blob differs between the two heads. The current PR #245 copy is not synchronized to the current PR #200 head.

Required disposition: resolve the owner decision about synchronizing `mt5/Experts/MGX_Risk_Manager.mq5`, then reconcile the stacked PR base and re-run all relevant checks. Do not merge either PR during this work.

## Target single-core topology

```text
MGX CENTRAL CORE (only authority)
  ├─ shared identity / account context / policy state
  ├─ data provenance and quality
  ├─ GFIMAC / MIEDS research capabilities
  ├─ technical, fundamental, news and market-structure analysis
  ├─ strategy research and proposal aggregation
  ├─ risk, prop-rule and compliance vetoes
  ├─ portfolio and account digital twin
  ├─ owner approval and decision ledger
  ├─ order lifecycle and reconciliation authority
  ├─ memory, validation and reporting
  └─ internal agents / councils / engines (subordinate capabilities only)
          |
          | authenticated, integrity-protected, account-bound,
          | expiring, single-use, replay-safe command
          v
  MGX MT5 EA adapter (no strategy or decision authority)
          |
          v
  MT5 terminal / broker
          |
          └── execution evidence and account state back to MGX
```

The diagram is a target design, not a claim that the protocol or runtime is already implemented.

## Mandatory fail-closed conditions

- No MGX connection or no valid MGX command: no new entry.
- Stale, malformed, conflicting, expired, replayed, duplicated, or wrong-account command: reject.
- Missing owner approval where required: reject.
- Risk/compliance veto: reject.
- Unresolved order outcome or evidence reconciliation gap: block new entries.
- EA may reject or further restrict a command; it may never increase risk, override a veto, or generate a fallback trade.
- Preserve `MGX_EXECUTION_BUILD_ENABLED=false`, `InpStartEnabled=false`, `InpAllowNewEntries=false`, and `execution_allowed=false`.
- Preserve hedging-only account validation: `ACCOUNT_MARGIN_MODE_RETAIL_HEDGING`.

## Ordered remediation plan

1. Resolve PR #200 / PR #245 source divergence and the pending Risk Manager version decision.
2. Define MGX central-core interfaces and ownership map; classify every package as an internal capability, adapter, evidence store, or operator UI.
3. Identify and remove duplicated decision logic and stale import/config references without deleting valid capability code.
4. Implement one shared MGX decision context and typed internal proposal/veto contracts.
5. Define the authenticated MGX-to-EA command protocol and EA-to-MGX evidence protocol; retain local fail-closed enforcement.
6. Connect all required MT5 evidence streams to MGX with schema/version validation, idempotency, provenance, and reconciliation.
7. Add architecture tests proving there is one decision authority and that the EA cannot generate a signal or submit a locally derived trade.
8. Re-run Python/Control Center/source CI; G2 remains separate and requires the owner's Windows MetaEditor evidence.
9. Keep both PRs Draft and unmerged until all required gates and owner reviews pass.

## Current gate status

- Python/source CI at PR #245 head: passed in the last observed run set.
- EA execution locks: source configured closed.
- EA subordinate-only architecture: not satisfied.
- MGX↔EA command protocol: not implemented/proven.
- Full MT5 evidence loop: incomplete.
- MetaEditor G2: not run.
- Demo validation score: unchanged at 2.5/7 (35.7%).
- Overall MGX completion: UNASSESSED; no defensible weighted deliverable matrix exists yet.
