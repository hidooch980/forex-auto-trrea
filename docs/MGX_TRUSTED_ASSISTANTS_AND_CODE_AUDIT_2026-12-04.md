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


## Second audit tranche — legacy app, Master Brain and MT5 bridge

### CRIT-03 — Legacy EA can place live orders without per-action human approval
Files: `mt5/Experts/ForexAIHybridScalper.mq5`, lines 13, 456–540, 551–558; `modules/master_brain/engine.py`, lines 227–247; `modules/master_brain/signal_bridge.py`, lines 78–112.
The legacy EA defaults `InpEnableLiveTrading=false`, but when manually enabled it can send BUY/SELL orders. The Master Brain sets `approved=True` whenever its weighted signal gates pass; the bridge converts that field directly into a signed `approved=1` message. The EA then checks the input toggle, bridge signature, signal freshness, risk sizing and market constraints, but no separate action-scoped human approval token is required for each live order. The bridge HMAC proves message integrity/authenticity by possession of the shared secret; it does not prove human approval.
Required fix: quarantine or explicitly deprecate this legacy EA, remove its live-order route from the active release, or implement a non-replayable, action-scoped human approval token verified at the terminal for every order. Until then, do not enable `InpEnableLiveTrading`; keep the legacy EA out of any production package.

### HIGH-09 — Two distinct MT5 EAs coexist
Files: `mt5/Experts/MGX_Risk_Manager.mq5` and `mt5/Experts/ForexAIHybridScalper.mq5`.
The first is the current standalone risk manager with new-entry defaults disabled; the second is a legacy AI bridge EA with an opt-in live-order path. Their different behavior, magic numbers, risk defaults and execution model can confuse installation and user expectations.
Required fix: designate one canonical release EA, label the other LEGACY / NOT FOR PRODUCTION, exclude it from release artifacts by default, and add CI assertions preventing accidental packaging.

### HIGH-10 — Master Brain output is not evidence-bound
File: `modules/master_brain/engine.py`, lines 20–29 and 181–249.
`AgentSignal` contains name, score, confidence, rationale, age and availability but no source IDs, dataset ID, as-of timestamp, quality status, model/version hash or independent-veto reference. Configured weights are explicitly priors, while the result can still set `approved=True` for BUY/SELL. This output contract is weaker than MGX's evidence-packet contract.
Required fix: enrich signals with provenance and point-in-time identity, make the output a research proposal rather than an execution approval, require independent risk clearance and action-scoped human approval before any downstream execution adapter.

### HIGH-11 — Signal bridge approval flag conflates model verdict and human authorization
File: `modules/master_brain/signal_bridge.py`, lines 78–112.
`publish_decision` derives the signed approval bit from `decision.approved`; there is no separate human approval object, approval ID, expiry, actor identity or consumed-approval ledger. HMAC signing alone does not provide authorization semantics.
Required fix: separate `research_eligible` from `human_authorized`; default the bridge to HOLD/research-only and require a verified one-time approval artifact with symbol, side, size/risk ceiling, stop, expiry, nonce and account/environment scope. Replay prevention must be persistent across terminal restarts.

### HIGH-12 — Backend account/server records are metadata, not connectivity
File: `apps/control_center/backend/app.py`, lines 54–59 and 203–269.
The API accepts a `demo/live` environment label and stores broker server/account metadata. This code does not establish a broker connection, but the UI wording could be misread as a live connection. Keep labels explicit: `saved profile only / not connected`; never store passwords or broker credentials in this registry.

### HIGH-13 — Backend emergency-stop state is process-local
File: `apps/control_center/backend/app.py`, lines 122–127 and 363–368.
The latch is a module-level boolean that resets to active on process restart and is not shared with the MT5 EA. It is not a durable or cross-process kill switch. Safe for the current preview-only API, but not acceptable as a future live execution control.
Required fix: do not advertise it as a production kill switch; future design requires durable, authenticated, monotonic stop state with terminal-side fail-closed polling/acknowledgement and independent audit.

## Second tranche verification
The new trusted-assistant registry tests and the configured full Python checks both passed on commit `abf0ab9ff1769a32397aad493ed5d5ff285c14f2`. This verifies the new blueprint contract and configured CI suite only; it does not close the critical approval findings above.


### CRIT-04 — Source artifact included the legacy live-capable EA
File: `.github/workflows/mgx-mt5-ea.yml`, previous package step.
The workflow previously zipped the entire `mt5/` directory, which included both the canonical `MGX_Risk_Manager.mq5` and legacy `ForexAIHybridScalper.mq5` with its opt-in live-order path. This made the downloadable artifact ambiguous and exposed an unsafe legacy alternative in the canonical package.
Remediation committed:
- Package allowlist now includes only `MGX_Risk_Manager.mq5`, its README, release/user docs, source test and local compile helper.
- Legacy EA is explicitly marked as legacy and excluded from the canonical artifact.
- Added `mt5/tests/test_release_artifact_scope.py` to prevent accidental re-inclusion.
Status: source change committed; latest CI must pass before this remediation is considered verified.


## Legacy retirement completed on branch
The following redundant/unsafe source files were removed from the active branch after the retirement review:
- Entire `modules/master_brain/` implementation, bridge, config and its tests. The MGX Think Tank/evidence dossier is the canonical research synthesis direction; the legacy model approval-to-bridge path is retired.
- `mt5/Experts/ForexAIHybridScalper.mq5`, the legacy live-capable EA. The canonical source artifact remains allowlisted to `MGX_Risk_Manager.mq5`.
- Root `app.py`, `config.py`, `engine.py`, and `guards.py`, which formed a duplicate static starter dashboard and had no canonical EA dependency.

The CI workflow no longer runs the retired Master Brain tests. The removed source remains available in Git commit history for recovery; it is not part of the active branch tree. This is not deletion from the repository's entire Git history.


## ERP integration migration after legacy Master Brain retirement
The first post-removal CI run exposed a real dependency: `modules/erp_api/router.py` imported the retired `modules.master_brain.engine`. Rather than restore the unsafe legacy module, the ERP research pipeline was migrated to `mgx.think_tank`:
- Agent evidence now requires explicit evidence IDs, source IDs, dataset ID, department ID and PASS quality state.
- Pipeline produces a provenance-bound MGX research dossier, not BUY/SELL approval.
- Risk reservation is no longer created automatically from model output.
- Output explicitly states `HUMAN_REVIEW_ONLY`, `execution_allowed=false` and `risk_reservation=null`.
- ERP tests were updated to verify the new fail-closed behavior.
This migration is under fresh CI verification; do not treat it as passed until the latest workflow completes.
