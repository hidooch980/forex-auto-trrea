# MGX Persisted Research Ranking Integration

## Scope

`MGXIntegratedStore.rank_and_persist_research_opportunities()` composes the
research ranking gates with the canonical local source registry and Phase 3
journal. It does not create another data store, scheduler, provider, broker
connection, order route, or autonomous execution path.

## Point-in-time source governance

- The store obtains source contracts, revisions, and caller-reported health
  from one verified registry snapshot at the requested UTC cutoff.
- Caller-supplied source-health maps and health bypasses are rejected.
- Every source referenced by supporting or contradictory evidence must be
  registered, reviewed, cover the exact instrument universe in this run, and
  have `RECENT_SUCCESS_REPORTED` state to pass the MIEDS gate.
- Missing, unreviewed, out-of-scope, stale, or failed source records remain
  ineligible. A reported success is not a network probe or proof of a live
  provider/broker connection.

## Immutable run audit

One run is appended as one idempotent Phase 3 `analysis_run` event using the
existing append-only hash chain. The payload includes:

- schema version and caller-supplied run ID;
- exact UTC cutoff, opportunity records, research contexts, and result;
- evidence IDs, source revisions, and source-health states;
- explicit human-review and execution-authority flags.

An identical retry returns the original journal event. Reusing an idempotency
key with a changed request is rejected. The journal is verified before source
snapshot evaluation and after append.

## Authority and limitations

- `human_review_required=True` and `execution_allowed=False` are invariant.
- The existing MIEDS risk/prop veto, freshness, source, session, trigger, and
  conflict gates remain authoritative.
- The existing numeric score is an unvalidated baseline. This integration
  does not claim calibrated probability, net expectancy, or strategy edge.
- `actor_ref` is caller-supplied attribution, not authenticated identity or
  signed human approval.
- Local hash chaining and SQLite append-only triggers are tamper-evident
  against ordinary writes, not independently anchored against a privileged
  filesystem owner. External protected backup and independent anchoring remain
  production dependencies.
- The API is a callable local integration. No running service, live market
  feed, continuous process, or production control center is implied.


## Final research-gate linkage invariant

A final `READY_FOR_HUMAN_REVIEW` decision may reference a ranking run only
when that exact opportunity appears in the persisted ranking result's
`best_opportunities` as `CANDIDATE_FOR_HUMAN_REVIEW`. A WAIT, REJECTED, or
otherwise non-ranked opportunity cannot be promoted by merely attaching its
ranking event ID. Blocked/waiting final decisions remain auditable and may
retain their ranking reference without claiming that the ranking gate passed.
