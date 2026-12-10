# MGX Autonomous Completion Roadmap

**Repository:** `hidooch980/forex-auto-trrea`  
**Baseline main SHA:** `2d110531b7e86c02d0b372c0857632b3c213801c`  
**Operating mode:** GitHub-only, branch + Draft PR, evidence-gated, fail-closed.

## Mission

Converge MGX into one integrated command, research, risk and EA-management system. Engines, desks, agents, councils, market intelligence and reporting are internal capabilities of MGX, not independent products or autonomous execution loops.

## Non-negotiable safety boundaries

- Never push directly to `main`.
- Never merge or close a PR without explicit owner instruction.
- Never delete a production module solely because names or responsibilities look similar.
- No paid service, hosted runtime, VPS, external API, broker adapter, or live feed is introduced.
- No live/demo order execution is enabled by source changes.
- Keep `MGX_EXECUTION_BUILD_ENABLED=false`, `InpStartEnabled=false`, `InpAllowNewEntries=false`, and `execution_allowed=false`.
- Preserve independent risk/prop vetoes and human review.
- No fabricated prices, broker data, agent execution, CI, MetaEditor or terminal evidence.
- Keep total-project progress `UNASSESSED` until a weighted deliverable matrix is backed by source, tests, dependencies and gate evidence.

## Execution phases and exit gates

### Phase 0 — Baseline and repository integrity
- Refresh default branch SHA, open PRs, branch ancestry and workflow results.
- Inventory all source modules, tests, workflows, docs, generated files and dependencies.
- Scan exact duplicate blobs and repeated names separately.
- Record branch divergence and overlapping PR file sets.
- Exit: deterministic inventory and no unreviewed branch overwrite.

### Phase 1 — Function-level duplication and ownership
- Build a symbol-level inventory of functions/classes and their import/call sites.
- Classify each pair as exact duplicate, semantic duplicate, compatible adapter, adjacent stage, or intentionally separate.
- Select one owner for each computational responsibility.
- Add equivalence tests before changing production call paths.
- Exit: every identified overlap has a canonical owner, compatibility contract and tests.

### Phase 2 — Shared market-data and technical primitives
- Canonicalize candle validation, confirmed pivots and point-in-time cutoffs.
- Characterize trendline algorithms before migration; latest-two-pivot and all-pairs geometry are not equivalent.
- Keep order-block/BOS/CHoCH lifecycle separate from line geometry unless a proven common contract exists.
- Exit: consumers use one validated candle/pivot contract; no future-bar leakage; old public interfaces remain compatible or have a documented migration.

### Phase 3 — Data quality and evidence lineage
- Keep raw source intake, evidence envelopes, freshness, completeness, source health and decision gates as distinct lifecycle stages.
- Remove duplicated checks only after identifying the authoritative contract.
- Verify source IDs, dataset hashes, rights basis, symbol identity, as-of time and immutable event IDs end-to-end.
- Exit: no decision can consume unverified, stale, conflicted or mismatched evidence.

### Phase 4 — Unified research orchestration
- One MGX/OMNIBRAIN coordinator.
- Canonical 24-desk assignment/output/status contract.
- Map each desk to existing callable modules and evidence schemas; absent callables remain `NOT_IMPLEMENTED`.
- No fixtures presented as deployed agent output.
- One canonical research decision and append-only journal event.
- Exit: complete desk coverage or fail-closed WAIT/NO_TRADE; no alternate final-decision path.

### Phase 5 — Unified risk, account and prop controls
- Separate portfolio exposure measurement, currency concentration policy, account survival and prop rule evaluation.
- Feed their results into one central risk permission gate.
- Independent risk/prop veto cannot be overridden by strategy, council or OMNIBRAIN.
- Preserve account identity, verified ruleset, cost model, drawdown, margin, position and restart-recovery invariants.
- Exit: one auditable permission result; missing/stale/uncertain inputs block new risk.

### Phase 6 — EA integration and lifecycle
- One MT5 EA and one controlled order lifecycle.
- Research intake remains read-only until all upstream gates and explicit human approval are satisfied.
- Reconcile accepted, rejected, partial, placed and closed states against broker-confirmed account evidence.
- Keep the hedging-account restriction and all execution locks.
- Exit: source-level contracts pass; broker/terminal claims require actual terminal evidence.

### Phase 7 — Verification and release gates
- Run all Python, registry, broker-intelligence, structural inventory and EA source tests.
- Run MetaEditor compile on Windows for each required artifact, with 0 errors and reviewed warnings.
- Run Strategy Tester and terminal restart/reconciliation tests.
- Run broker demo only after explicit authorization and verified broker/account setup.
- Exit: each gate has an artifact, SHA, logs and reviewer decision. CI success is not MetaEditor or broker verification.

### Phase 8 — Operational readiness and governance
- Produce a dependency graph, module ownership registry, decision lifecycle map, risk register, recovery instructions and operator runbook.
- Remove dead code only after zero call sites, tests and compatibility review.
- Keep all changes traceable through PRs and auditable evidence.
- Exit: no duplicate authority, no orphaned module, no unsupported readiness claim.

## Current evidence snapshot

| Work item | Current status | Evidence / limitation |
|---|---|---|
| Exact duplicate blob scan | Completed for prior inspected source set | Only empty `__init__.py` blobs repeated; semantic duplication not ruled out |
| Whole-project static inventory | Draft PR #235 | Deterministic inventory and integration registry; not production runtime proof |
| Function-level ownership audit | Draft PR #243 | Documents confirmed and potential overlaps |
| Candle validation + confirmed pivot ownership | Implemented on branch in Draft PR #244 | Geometry is canonical; market-structure APIs retained as adapters |
| Pivot parity tests | Added in PR #244 | Python checks, registry tests and broker-intelligence tests passed |
| Trendline ownership | Not complete | Two algorithms have different candidate selection and output schemas |
| OMNIBRAIN unified research entrypoint | Draft PR #241 | Local Phase 3 journal to MIEDS to OMNIBRAIN planning; no deployed agents |
| Canonical research decision | Draft PR #242 | CI passed; human review required; execution disabled |
| 24-desk real callable mapping | Not complete | Fixtures are not real agent runtime |
| Risk and prop end-to-end integration | Partial | Independent modules exist; full runtime chain remains to be verified |
| MT5 MetaEditor compile | Blocked pending Windows/MetaEditor artifact evidence | No real compile claim |
| Strategy Tester / terminal runtime | Not run | Requires MT5 terminal and test environment |
| Production/demo execution | Locked | No authorization or runtime evidence |

## Progress accounting

- Overall MGX progress: `UNASSESSED` pending weighted deliverable inventory and evidence.
- Historical demo score: `2.5/7 = 35.7%`; do not increase based on source changes or CI alone.
- No percentage is inferred from file counts, line counts, PR count or planned work.

## Work continuation rule

At each iteration: refresh the target branch and relevant PR head; choose the smallest high-impact dependency; inspect callers and tests; make one reversible branch change; run the narrow tests and full applicable CI; inspect results; update the ownership map and risk register. If a required runtime or external artifact is unavailable, mark the gate blocked rather than simulating success.
