# MGX branch reconciliation — PR63

## Lineage and scope

This reconciliation is based on the persisted ranking branch at
`302fcefa4fa5378d39613f1df708142faff8842a` (PR62) and incorporates the
independent mandatory research-gate/audit chain ending at
`075593216f2882a607351a3d6bd03909be0741e1` (PR55). Both chains share the
technical research pipeline base `d7d5c489eebc52c05564355845ab6cbe9ef39cec`.
The reconciliation preserves both lineages as merge parents and resolves the
overlap in `mgx/integrated_store.py` explicitly.

## Capabilities retained

- PR53: the final research gate requires valid strategy-validation and
  pre-trade-council SHA-256 references; the orchestrator requires both typed
  stages and verifies report integrity and opportunity/instrument/time
  alignment. Missing or disabled stages fail closed.
- PR54: typed strategy/council reports are validated before a
  `research_gate_decision` is appended. Blocked decisions remain auditable;
  a ready-for-human-review decision cannot be persisted without both valid
  reports. The event type is registered in the Phase 3 journal.
- PR55: the Control Center exposes a read-only, paginated and redacted
  `GET /api/mgx/research-gate-decisions` endpoint. Pagination follows the
  canonical journal sequence, including non-research events.
- PR62: store-governed opportunity ranking and its idempotent
  `analysis_run` audit event remain present. The store-owned source registry
  and health gates are not replaced by caller-supplied overrides.

## Journal model and limits

The ranking operation and final research-gate persistence remain distinct
journal event types: `analysis_run` and `research_gate_decision`. Both use
the same local Phase 3 journal, but this reconciliation does not invent an
implicit parent/child run link or claim a single atomic end-to-end transaction.
Ready-for-human-review decisions now require an explicit `analysis_run` event ID.
The store resolves that event from the same verified journal, checks the event
schema and non-execution flags, and matches every evaluation's opportunity ID;
strategy and council instrument/time identity are checked when present. The
research-gate event stores the upstream event ID, sequence and event hash. The
read path re-resolves and verifies that reference before returning audit rows.
The two appends remain separate transactions: this is a verifiable lineage link,
not an atomic cross-event transaction.

The API redacts account IDs, source IDs, evidence IDs and full report payloads.
The journal remains local SQLite with a local hash chain; it is not externally
anchored immutable storage. `actor_ref` is attribution, not authenticated
human identity. No live provider, continuous scheduler, broker/account
connection, order route, or autonomous execution is added. Human approval
remains mandatory and execution remains disabled.

## Validation expected

The combined CI suite must cover the typed final-gate checks, idempotent
research-gate persistence, redacted API authorization and pagination, plus the
PR62 ranking and source-health tests. A successful CI run validates source
and test behavior only; it does not establish production readiness or live
data connectivity.


## Account Survival before opportunity ranking

The canonical persisted technical/account path now enforces this order:
1. Persist the exact technical assembly and its accepted-evidence manifest.
2. Run the store-owned Account Survival gate with registry-bound account
   snapshot provenance, applicable rules, sizing and trade-permission checks.
3. Only when the account guard passes and the permission decision is
   `APPROVED` or `APPROVED_WITH_LIMITS`, derive the MIEDS risk/prop status
   from that verified result and persist the research ranking event.
4. Persist the final research-gate decision, linked to the technical event and,
   when ranking ran, the later ranking event.

Caller-supplied `risk_gate` / `prop_gate` values are never promoted to make a
candidate rankable. An account WAIT, veto, unverified ruleset, missing evidence,
or incomplete permission prevents ranking. A passing account whose MTF/news/
cost/freshness ranking context fails receives a WAIT/REJECT/INSUFFICIENT_DATA
final disposition, not READY_FOR_HUMAN_REVIEW. The ranking context remains
caller-supplied and is not proof of independent live MTF/news feeds.


Scanner hard stops are retained as final audit decisions even when they are
excluded from the Account Survival candidate set. A MIEDS BLOCKED/VETO result,
pre-account WAIT, or expired setup is converted to a typed non-ready
`research_gate_decision`; no ranking event is fabricated for it.


## Account-guard evidence required for READY

A ranking event can be created for exploratory research without an account
proof, but it cannot support a final `READY_FOR_HUMAN_REVIEW` decision unless
its payload links a prior `account_guard_decision` event. The resolver checks
the exact opportunity, event type/schema, sequence/hash, healthy Account Twin,
empty guard blockers, passing compliance state, approved trade-permission
status, and clean account/rules source-validation states. The canonical
technical flow persists the account-guard event after Account Survival and
before ranking. Direct ranking calls without that reference remain
research-only and cannot be promoted by the final-gate resolver.
