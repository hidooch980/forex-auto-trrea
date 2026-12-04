# MGX Full Code Audit & Trusted Specialist Assistants — 2026-12-04

## Audit scope and evidence
Repository: `hidooch980/forex-auto-trrea`
Branch: `mgx/metatrader-ea-offline-v1`
Audited PR: #13 (open, Draft, unmerged)
Audited head: `8d1505d7af3015d50d01f83b069b87450d022bb8`
The audit inspected the recursive repository tree, MGX governance/ledger/registry/decision/council/memory/market-hall modules, specialist role registry, CI workflow and selected tests. This is a first audit tranche, not a claim that every line in every repository file has been independently reviewed.

## Verified CI state at audit time
- Python checks: success on audited head.
- MGX Broker Intelligence Tests: success on audited head.
- These CI results prove the configured automated checks passed; they do not prove MetaEditor compilation, MT5 Strategy Tester behavior, broker demo execution, runtime security or production readiness.

## Critical findings

### CRIT-01 — Caller-asserted trusted approval flag
File: `mgx/authority.py`, lines 59–70.
The function accepts `trusted_approval_verified: bool` from its caller and treats True as proof. If a route passes client-controlled data into this argument, the owner-gated action can be bypassed. The module is documented as a policy primitive and is not currently system-wide enforcement, but its API is unsafe to integrate as-is.
Required fix: remove the boolean proof parameter; accept an action-scoped approval object and a verifier injected only by a trusted server-side boundary. Deny when verifier is absent, errors, or returns anything other than literal True.

### CRIT-02 — Self-asserted reviewer role can record approval
File: `mgx/decision_registry.py`, lines 244–286; tests lines 65–79.
The caller supplies `reviewer_identity_id` and `reviewer_role`; the registry only compares strings. Any caller able to invoke this method can claim `OWNER_FINAL_REVIEW`. The current test explicitly demonstrates approval by an arbitrary `owner-final` label. There is no authenticated actor or trusted role verifier.
Required fix: require a trusted server-side review authorizer; require an independent review event before final owner approval; require the authenticated owner principal for final approval; add a distinct risk-veto outcome and ensure veto cannot be overridden by synthesis or ordinary owner approval.

## High-priority findings

### HIGH-01 — Duplicate governance policy engines
Files: `mgx/authority.py` and `mgx/governance.py`.
They model overlapping sensitive actions with different enums and different approval semantics. `governance.py` uses an injected verifier and expiry/scope checks; `authority.py` uses booleans. This creates policy drift and makes it unclear which is canonical.
Required fix: one canonical authorization service; role capability policy delegates sensitive approval verification to the action-scoped verifier. Add parity and bypass tests.

### HIGH-02 — Central dossier accepts insufficiently validated packets
File: `mgx/think_tank.py`, lines 89–155.
Role IDs are not checked against the role registry; packet IDs can repeat; stance types are not validated; packet and dossier timestamps are not parsed or compared; minimum packet count is not type/range checked; required department IDs are not validated; evidence/source strings are not validated. The packet does not bind to a subject/instrument ID, so a packet for another asset can be included.
Required fix: validate all enums, unique packet IDs, UTC timestamps, as-of alignment, known role/department IDs, non-empty string IDs, minimum packet constraints and subject binding.

### HIGH-03 — Council composition checks are incomplete
File: `mgx/councils.py`, lines 50–85.
The validator checks that each required function exists, but it does not require exactly one member per function or validate state/member types and independence-group assignments. Invalid state values can cause a KeyError in transition lookup.
Required fix: validate schema/types, exactly one accountable member per function, reviewer/veto role identities and independent groups; return typed validation errors rather than runtime exceptions.

### HIGH-04 — Memory graph semantic and temporal validation is incomplete
File: `mgx/memory_graph.py`, lines 50–97.
Timestamps and content hashes are not validated; source IDs are not resolved against SOURCE nodes; edge relation semantics are not enforced (e.g. SUPPORTED_BY target kind); cycle-safe traversal may include the starting node when a cycle exists and does not report the cycle as invalid.
Required fix: enforce UTC/hash format, source references, relation endpoint types, explicit cycle policy and deterministic ancestor semantics.

### HIGH-05 — Market hall routing validates only a subset of the job contract
File: `mgx/market_halls.py`, lines 45–80.
Hall validation does not check department IDs against the canonical department registry, asset-class uniqueness, or capacity type. Routing does not validate timestamp/timeframe/priority types or instrument membership, and returns ACCEPTED even though no queue or worker is connected.
Required fix: rename status to `ROUTABLE_FOR_RESEARCH` or clearly preserve contract-only semantics; validate schema, UTC, instrument and departments. Keep capacity explicitly marked unmeasured.

### HIGH-06 — Ledger import and verification need stronger malformed-input handling
File: `mgx/ledger.py`.
The ledger correctly hash-chains canonical JSON and documents that local JSONL is not immutable storage. However, verification should be hardened against malformed event fields/payload shapes so invalid imported objects always return False or a typed validation error rather than leaking unexpected exceptions. A recomputed chain is not proof of authorized authorship.
Required fix: strict event schema, typed payload validation per event type, signed actor identity, concurrency-safe append and independent head anchoring.

### HIGH-07 — Specialist agent contracts are not machine-validated or wired
Files: `agents/registry.yaml`, `agents/README.md`, `mgx/think_tank.py`.
The YAML has 11 role entries; the Think Tank has 16 thought-role blueprints; departments have 12 entries. They are separate registries with no canonical mapping, no YAML schema validation in CI and no deployed agent runtime. README language about BUY/SELL/HOLD research decisions should be reconciled with the stricter MGX human-review-only dossier contract.
Required fix: one canonical specialist registry with unique IDs, capability scopes, evidence contracts, independence groups, human-review rules and no execute/approve capability. Validate it in CI.

### HIGH-08 — Repository boundaries and legacy duplication
The repository includes MGX research modules, MT5 EA sources, legacy app/backend, Android scaffolding, and other strategy/risk modules. There are multiple governance and risk implementations, two EA source files, root-level compatibility modules and backend copies. The tree alone does not establish which are active, deprecated or integrated.
Required fix: define product boundaries, canonical module ownership, deprecation metadata, import/dependency map and an integration matrix. Do not delete legacy files until usage is proven.

## Medium-priority findings
- Department registry checks dependency references but not dependency cycles or actual identity assignments.
- Asset registry validates snapshot structure but does not itself fetch/verify provider data; non-EVM address validation remains adapter-specific.
- Broker due diligence consumes supplied evidence only; it is not an independent regulator crawler or broker certification.
- Execution Lab is descriptive and offline; fee completeness, clock synchronization, quantity normalization and dataset sampling methodology require stronger contracts.
- CI compiles `apps` and `modules`, not every Python file at repository root; MGX tests execute imports but do not replace whole-repository compile/type/lint checks.
- Current CI does not compile MQL5 with MetaEditor or validate terminal/demo behavior.

## Trusted specialist assistant blueprint — Phase 1
The new `mgx/trusted_assistants.py` defines 16 bounded specialist roles:
A01 ARIAN PRIME coordinator; A02 Market Data Sentinel; A03 Macro Intelligence Analyst; A04 News Verification Editor; A05 Technical Structure Analyst; A06 Quantitative Research Scientist; A07 Liquidity & Execution Observer; A08 Broker Due-Diligence Specialist; A09 Crypto Protocol Analyst; A10 Cross-Asset Intelligence Analyst; A11 Strategy Validation Scientist; A12 Independent Portfolio Risk Officer; A13 Red-Team Critic; A14 Decision & Evidence Auditor; A15 Security & Governance Auditor; A16 Chief Synthesis Judge.

Trust model:
- These are blueprints, not active AI agents or authenticated identities.
- Every role has read scopes, bounded write scopes, required evidence and prohibited actions.
- No assistant can approve or execute.
- Only the independent risk officer can issue a veto; the coordinator and synthesis judge cannot.
- All outputs require human review.
- Real trust still requires authenticated identities, signed provenance, server-side authorization, isolated tool credentials, immutable audit and bypass-tested enforcement.

## Audit execution plan
1. P0: fix caller-asserted approval and reviewer-role spoofing.
2. P1: harden decision registry, dossier, councils, memory graph, market halls and ledger schemas.
3. P1: consolidate authorization into one canonical policy and add route/worker bypass tests.
4. P1: unify agent, thought-role and department registries with CI schema validation.
5. P2: inventory all repository files and produce import/dependency/ownership map; mark legacy components.
6. P2: add full Python compile, lint, type and security checks; keep MQL5 compile as a local MetaEditor gate.
7. P3: only after contracts pass, implement assistant runtime, task orchestration, protected evidence storage and dashboard.

## Acceptance criteria
- All identity/role decisions come from trusted server-side authentication, never request fields.
- Missing verifier, unknown role, stale evidence, invalid timestamp, duplicate ID or mismatched subject fails closed.
- Independent veto is non-overridable by coordinator, judge or owner synthesis.
- All assistant tool calls are capability-scoped and logged.
- Every finding has file/line, severity, reproduction test, owner and acceptance test.
- PR remains Draft until all CI, integration, security and local MT5 acceptance gates pass.
