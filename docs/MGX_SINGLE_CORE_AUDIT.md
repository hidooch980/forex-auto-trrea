# MGX single-core architecture audit

Audit baseline: PR #245 merge commit `81af13773a9cd3856fa2bc28f2dcb9a20ab0a6e7` on 2026-12-10 (stacked on PR #200).
Status: findings only; no MQL5 source, execution behavior, broker integration, or runtime permissions changed by this audit.

## Owner-approved architectural invariant

MGX is one logical system with exactly one central authority for orchestration, analysis aggregation, decision state, risk governance, account state, order lifecycle, evidence, and reporting.

All engines, agents, councils, departments, scanners, research packages, risk guards, and account profiles are subordinate capabilities inside that one MGX system. They may return typed proposals or vetoes, but they do not own an independent decision loop or execution authority. The EA consumes only the canonical command produced by the MGX central orchestrator after it has consumed and reconciled the internal engines' and agents' outputs; the EA does not connect to agents or engines directly.

The MT5 EA is a subordinate execution adapter only. It must use MGX's internal engines and agents indirectly through the central orchestrator's canonical decision and command. It must not create signals, choose strategies, determine direction, entry, stop loss, take profit, size, or independently manage the order lifecycle. It may enforce local fail-closed safety constraints and reject invalid MGX commands. MGX remains the sole decision and lifecycle authority.

No order execution is authorized by this document. The existing execution locks remain closed.

## Evidence-based findings at the audit baseline

### 1. EA is not yet a subordinate execution-only adapter

File: `mt5/Experts/MGX_Risk_Manager.mq5`

- The current PR #245 Risk Manager source blob is now identical to PR #200 (`f7cd0f0a0688bb5785f5b0ccaed31dd73acf61c3`); this was a content-only synchronization, not a new trading-logic change.
- `OnTick()` now fails closed with `MGX_COMMAND_CHANNEL_NOT_IMPLEMENTED`; the event-loop source test verifies it does not call `GetSignal()`, `PlaceEntry()`, `ManagePositions()`, or `IsNewBar()`.
- The source still contains dormant local `GetSignal()`, `PlaceEntry()`, `ManagePositions()`, indicator handles, `CTrade`, `trade.Buy()`, `trade.Sell()`, and `trade.PositionModify()` implementations. The compile-time execution flag is false and both new-entry input gates default false.
- Manual chart trade actions and `trade.PositionClose()` are absent from the current source; chart events are display-only and fail closed.
- The dormant local signal/entry/position-management implementation remains architectural debt even though the current event loop does not invoke it and execution locks remain closed.

Required disposition: remove the dormant EA-owned strategy, signal, entry-parameter and position-management code in a separately reviewed adapter-only refactor. Then implement the authenticated MGX command consumer and evidence return path. No execution enablement is part of that work.

### 2. MGX now has a single-core orchestration boundary, but capability wiring is incomplete

- `mgx/orchestrator.py` implements one in-process `MGXCore` coordinator with a typed capability registry, shared research request, packet identity/timestamp validation, central dossier synthesis, risk-veto/conflict handling and fail-closed capability errors.
- The core returns a canonical research state only; `execution_allowed` is always false and `command` is always null. Independent human review is never asserted by an AI capability.
- `mgx/think_tank.py` remains the central synthesis implementation; `mgx/governance_control_plane.py` supplies the fail-closed workflow gate.
- `mgx/capability_adapters.py` registers the existing closed-bar quality capability (`mgx.market_data_quality`, D03) and contextual news capability (`mgx.news_ai`, D07). Both emit typed evidence packets with dataset/source provenance; news stance is deliberately `NO_VIEW` and is not a trade signal.
- `mgx/risk_capability_adapters.py` now adapts the existing portfolio and behavioral guards into two independent MGXCore veto capabilities (D10 and D12). Both require explicit account/portfolio/behavior snapshots, owner-supplied policy objects, source IDs, dataset IDs, policy version, and timezone-aware snapshot timestamps; missing or stale context fails closed. No guard defaults are silently selected by the adapter.
- `build_mgx_capabilities()` composes the market-quality, news-context, portfolio-risk-veto, and behavior-risk-veto bindings into one canonical registry for one `MGXCore`; it does not create another coordinator or process.
- The risk adapter rejects mismatches between the proposal risk percentage and the USD stop-risk amount relative to portfolio equity, rejects inconsistent stop-loss/data-validity states, and rejects boolean values masquerading as numeric portfolio limits.
- These adapters consume operator-supplied local snapshots only. They perform no network fetch, do not synthesize missing prices or sources, and never authorize orders. Missing context/provenance, stale snapshots, invalid policy, or either risk veto results in fail-closed behavior.
- Technical strategy, broader fundamental research, scanners, broker intelligence, prop-rule verification, and other agent packages are **not yet all registered and wired** to this core. No autonomous agent fleet is implied.
- `mgx/phase2_journal_bridge.py` records typed service outputs; it is not the central orchestrator or an execution authority.
- `mgx/phase3_runtime.py` is a local append-only SQLite research/evidence journal, not an identity provider, authenticated command authority, remote service, broker adapter, or execution service.
- `actor_ref` is caller-supplied attribution and is not proof of identity or approval.

Required disposition: extend the same registry with typed adapters for the remaining existing MGX capabilities, including shared market/account/policy context and independently sourced risk/compliance vetoes. Do not create independent processes or parallel decision loops. Trusted owner approval and authenticated EA command authority remain unimplemented.

### 3. MT5-to-MGX evidence loop is incomplete

Documented and source-checked gaps:

- Quote CSV and closed-OHLC CSV have local Python importers into the MGX research journal.
- No Python importer was found for the EA risk-state snapshot, audit CSV, deal-evidence CSV, or MQL5 order-lifecycle CSV.
- `mgx/order_lifecycle.py` is a separate offline JSONL reference journal; it is not wire-compatible with `mt5/Include/MGX_Order_Lifecycle.mqh`.
- The current Phase 2 bridge accepts typed Python dataclass results and is not an MT5 CSV reader.

Required disposition: define one versioned MGX↔EA protocol and a complete evidence/reconciliation path. Do not treat a CSV file, boolean flag, or research output as an execution permit.

### 4. Branch synchronization remains a prerequisite

At the latest live GitHub check:
- PR #200 head: `8cd22eb2c7a3d81ddc3d39995dd7b45406f3c3ff`.
- PR #245 merge commit: `81af13773a9cd3856fa2bc28f2dcb9a20ab0a6e7`, with PR #200 head as its second parent.
- PR #245 is now 40 commits ahead and 0 behind PR #200; the stacked branch comparison is no longer diverged.
- The five overlapping paths were reconciled: CI workflow retains the migrated `mgx/` paths and pytest compatibility run; MT5 EA workflow retains the stronger PowerShell parser check; Risk Manager source is blob-identical to PR #200; EA source tests include both new PR #200 authority tests and the updated Stage-A behavior checks; compile-script tests retain both structural-finally and lifecycle-include hash checks.
- No PR was merged or closed; PR #245 remains Draft.

Required disposition: continue capability wiring and adapter-only EA refactor. Do not merge either PR during this work.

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
2. Wire existing internal analysis/risk/account capabilities to `MGXCore` through typed adapters and one shared context; do not create independent engines or runtimes.
3. Remove dormant EA-owned signal/strategy/entry/position-management code and keep the EA as a command consumer only.
4. Define the authenticated MGX-to-EA command protocol and EA-to-MGX evidence protocol; retain local fail-closed enforcement.
5. Connect all required MT5 evidence streams to MGX with schema/version validation, idempotency, provenance, and reconciliation.
6. Reconcile PR #245's remaining 15-commit divergence and workflow differences with PR #200.
7. Add architecture tests proving there is one decision authority and that the EA cannot generate a signal or submit a locally derived trade.
8. Re-run Python/Control Center/source CI; G2 remains separate and requires the owner's Windows MetaEditor evidence.
9. Keep both PRs Draft and unmerged until all required gates and owner reviews pass.

## Current gate status

- PR #245 merge commit CI: all four PR workflows passed (Python checks, MGX Registry Tests, MGX Broker Intelligence Tests, MGX MT5 EA Source Validation).
- `mgx/tests`: 1131 passed and 98 subtests passed; Control Center: 69 passed.
- EA execution locks: source configured closed.
- EA event loop no longer calls local signal/entry/position-management functions, but dormant local implementations remain in the file; adapter-only architecture is not yet satisfied.
- MGX single-core orchestration boundary: implemented and tested as an in-process typed coordinator; full package/capability wiring is not complete.
- MGX↔EA command protocol: not implemented/proven.
- Full MT5 evidence loop: incomplete.
- MetaEditor G2: not run.
- Demo validation score: unchanged at 2.5/7 (35.7%).
- Overall MGX completion: UNASSESSED; no defensible weighted deliverable matrix exists yet.

### Capability wiring update — 2026-12-10

The canonical registry has expanded from four to six subordinate capabilities, all invoked by the same MGXCore:

- market_data_quality (D03): existing closed-bar quality validation.
- market_structure_research (D01): confirmed pivots, order-block candidates and trendline candidates using mgx.market_structure.
- technical_indicator_research (D06): existing ATR, RSI, Fibonacci and cumulative-window VWAP descriptors using mgx.technical_indicators.
- news_context (D07): existing news analyzer, with NO_VIEW stance and explicit context-only limitation.
- portfolio_risk_veto (D10): existing portfolio guard with explicit snapshot and policy context.
- behavior_risk_veto (D12): existing behavior/account guard with explicit snapshot and policy context.

The two technical bindings share the operator-supplied closed-bar dataset and source lineage with D03. They emit separate typed evidence packets and compute descriptive research outputs only. Confirmed pivots respect their right-side confirmation window; order blocks and trendlines are explicitly candidates, not trade signals. Technical capability errors or insufficient indicator history fail closed.

The canonical registry is composed by build_mgx_capabilities(); no new coordinator, service, network path or parallel agent runtime was added. CI on code head d67816ffe12a3adb024a2b37e32703a94e161b0e passed: Python checks (push and PR runs), MGX Registry Tests, MGX Broker Intelligence Tests, and MGX MT5 EA Source Validation. Tests include a six-packet dossier and risk-veto override case. These are source/CI results only; they do not prove live data quality, trading performance, MetaEditor compilation, or EA integration.

Remaining unconnected areas include fundamental/macro research, wider economic-calendar intelligence, opportunity scanner/MIEDS integration, broker/prop-rule evidence adapters, specialist agent/council orchestration beyond role contracts, durable memory/learning feedback, and the MGX↔EA authenticated command/evidence protocol. Overall project completion remains UNASSESSED.