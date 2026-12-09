# MGX implementation foundation

This package provides provider-neutral asset metadata validation, fail-closed research governance contracts, forecast scoring utilities, a crisis-scenario catalogue and an evidence-based broker due-diligence engine. Broker assessment consumes supplied evidence only; it is not a broker data feed, account connector or trading service.

## Canonical MGX organization

- `organization.py`: single organizational registry for four divisions, 12-department primary ownership, independent D12 oversight, 10 shared services, six market halls, seven asset-council functions and four debate seats. Structural contract only; no staff or autonomous agent fleet is implied.
- `tests/test_organization.py`: cross-checks the canonical registry against departments, halls, thought-role blueprints and assistant blueprints.
- Master charter: `docs/MGX_MASTER_ORGANIZATIONAL_ARCHITECTURE.md`.

## Modules

- `registry.py`: canonical Forex/Crypto instrument metadata validation and eligible top-N snapshot checks.
- `governance.py`: action-scoped approval evidence, expiry checks, trusted-verifier requirement and unconditional live-order denial.
- `intelligence.py`: binary Brier score, forecast-record validation and a crisis scenario catalogue.
- `ledger.py`: local hash-chained research event ledger; corrections append new linked events and JSONL import verifies tampering. Local files are not immutable production storage.
- `brokers.py`: evidence-backed broker/legal-entity due diligence, weighted research scoring, stale-evidence handling, hard-stop classification and disabled MT5 handoff.
- `execution_lab.py`: offline CSV parser and stratified execution metrics for spread, directional slippage, rejects/requotes and latency; suppresses rankings and flags insufficient samples.
- `market_structure.py`: offline Order Block and support/resistance trendline candidates from supplied OHLCV; confirmed pivots prevent premature use, third-touch validation is explicit, and every output is research-only (never an order signal).
- `analysis_units.py`: independent volatility, regime, relative-volume, liquidity-sweep, confirmed-structure-break and multi-timeframe comparison units. Outputs are descriptive measurements/candidates, not entries or votes.
- `data_quality.py`: non-destructive OHLCV cadence/gap, range-outlier and zero-volume diagnostics. It flags anomalies for review and never silently drops or repairs candles.
- `departments.py`: governed registry of 12 specialist departments, separation-of-duties roles, dependencies and fail-closed readiness. Operating-model contract, not deployed agents.
- `market_halls.py`: six research halls, immutable job envelope, quality/provenance-aware routing, per-hall capacity decisions and stable instrument sharding. No queue or worker fleet is connected.
- `think_tank.py`: MGX Central Brain coordination contract, 16 specialist thought-role blueprints, evidence-packet schema, conflict handling and fail-closed dossier synthesis. Roles are not deployed AI agents; synthesis never authorizes trades.
- `memory_graph.py`: typed research-memory nodes/edges, provenance validation, correction-link checks and cycle-safe ancestry tracing. Contract only; no graph database or automated memory service.
- `councils.py`: asset-council lifecycle, seven-function composition and independent reviewer/veto identity separation. Contract only; no councils are staffed or activated.
- `decision_registry.py`: typed evidence capture, decision records, counter-evidence, assumptions, invalidation conditions and review events over the existing hash-chained ledger. Reviewer role strings are unverified audit claims; APPROVED transitions are disabled until authenticated owner workflow integration.
- `authority.py`: least-privilege role/action policy for research, review, veto, audit and operations. Owner-gated actions fail closed until an authenticated approval adapter is integrated; generic research approval and live orders are denied.
- `trusted_assistants.py`: 16 specialist assistant blueprints with explicit read/write scopes, evidence requirements, prohibitions, independent veto separation and no approval/execution rights.
- `financial_advisory.py`: 16-role financial advisory council blueprint covering financial planning, IPS, asset allocation, macro/FX, equities, rates, commodities, digital assets, portfolio risk, tax/regulatory context, suitability and governance. It is research-only and cannot approve or execute.
- `governance_control_plane.py`: 14 capability blueprints, role-scoped research authority, independent veto and canonical owner/control-domain synchronization.
- `phase2_services.py`: offline asset lifecycle, gross portfolio exposure, deterministic stress scenarios, execution-cost estimation, model-risk lifecycle and provenance-first research library.
- `tests/`: deterministic synthetic fixtures; no real market data.

## Governance integration contract

Sensitive actions require an approval record scoped to the exact action, with an approver ID, issue/expiry timestamps and a trusted verifier supplied by the application boundary. Missing verifier, verifier exception, invalid timestamp, expired approval, or scope mismatch denies the action.

The approval verifier must authenticate approval evidence using a trusted server-side identity/signature mechanism. A client-supplied boolean or client-created approval object is not proof of authorization. The current module is a reusable policy primitive; it is not yet integrated into every legacy route, worker, broker adapter or UI action. Do not treat it as complete system-wide enforcement.

Live order actions are always denied by this foundation, even if a caller supplies approval evidence. The live order path is not implemented here.

## Asset registry contract

- Forex symbols must be discovered from an actual broker/provider instrument catalogue. Broker suffixes stay in `provider_symbol`; the normalized pair remains in `canonical_symbol`.
- Crypto identity includes canonical asset identity, network, contract address, venue and provider instrument. Ticker text alone is not an identity.
- EVM networks require a valid 20-byte hexadecimal contract address. Non-EVM networks retain network-specific address validation as a future adapter responsibility.
- Snapshot timestamps must be explicit UTC timestamps.
- Duplicate asset IDs and duplicate provider/venue/instrument tuples fail.
- Quarantined and inactive records remain visible for audit but do not count toward an eligible top-N snapshot.
- A top-N crypto snapshot is complete only when exactly N active crypto records have unique ranks 1 through N.
- Synthetic fixtures are test-only and never substitute for provider data.

## Broker Intelligence boundaries

- Unknown is not pass; verified findings require evidence IDs and criterion-appropriate source types.
- Regulator identity, withdrawal and enforcement failures can trigger hard stops.
- Evidence older than 365 days becomes unknown in the scoring run.
- A research score is not an endorsement or legal/safety certification.
- MT5 handoff always has enabled=false, all account/order permissions false, no credentials and no instrument specs until independently verified from the user's actual terminal.
- No real broker is scored by the synthetic test fixtures.

## Market Structure boundaries

- Order Blocks are algorithmic price-action zones, not proof of actual institutional resting orders.
- Trendlines are geometric candidates; two pivots define a candidate and a third in-tolerance touch is separately recorded.
- Pivots are usable only after their right-hand confirmation window closes.
- A zone touch, mitigation, invalidation, trendline touch or break is not a standalone entry/exit instruction.
- No data provider, chart terminal, broker or order route is connected.

See `docs/MGX_ORDER_BLOCK_TRENDLINE_LAB.md`, `docs/MGX_ADVANCED_ANALYSIS_UNITS.md`, `docs/MGX_DATA_QUALITY_GATES.md`, `docs/MGX_12_DEPARTMENT_OPERATING_MODEL.md`, `docs/MGX_SCALABLE_MARKET_HALLS.md`, `docs/MGX_CENTRAL_BRAIN.md`, `docs/MGX_MEMORY_AND_COUNCILS.md`, `docs/MGX_DECISION_EVIDENCE_REGISTRY.md`, `docs/MGX_AUTHORITY_POLICY.md`, `docs/MGX_TRUSTED_ASSISTANTS_AND_CODE_AUDIT_2026-12-04.md` and `docs/MGX_THINK_TANK_AUDIT_2026-12-04.md`.


- `prop_firm_owner_review.py`: deterministic local JSON dossier joining exact identity assessment, product/phase-scoped snapshot, archived source verification and an exact candidate ledger event. Owner dispositions are self-asserted labels only; ACCEPT_FOR_REVIEW never activates rules. CLI: `python -m mgx.prop_firm_owner_review`; see `docs/MGX_PROP_FIRM_OWNER_REVIEW_PACKAGE.md`.
- Tests: `test_prop_firm_owner_review.py` covers pending/accept/reject, missing or changed source, invalid ledger, identity/scope mismatch, candidate-ledger linkage, deterministic output and omission of raw broker metadata.

## Prop-firm identity and offline rule review

- `prop_firm_identity.py`: exact owner-reviewed firm alias matching and scoped rule snapshot comparison.
- `prop_firm_offline_bridge.py`: offline MT5 metadata and manually imported rule snapshot assessment; no network or activation.
- `prop_firm_rule_ledger.py`: local JSONL append-only, SHA-256 hash-chained audit history; every new event requires an archived source file whose real bytes match `content_sha256`. Ledger verification checks all archived source files when an evidence root is supplied; CLI verification requires it. Tamper-evident only, single-writer, no signatures or external anchor.
- Tests: `test_prop_firm_identity.py`, `test_prop_firm_offline_bridge.py`, `test_prop_firm_rule_snapshot_bridge.py`, and `test_prop_firm_rule_ledger.py`.
- Workflow and limitations: `docs/MGX_PROP_FIRM_OFFLINE_RULE_REVIEW.md` and `docs/MGX_PROP_FIRM_RULE_AUDIT_LEDGER.md`.
- `prop_firm_review_workflow.py`: ordered offline identity, product/phase, rule-change, and owner-review journal; distinct operator labels and UTC timestamps; acceptance is review-only. See `docs/MGX_PROP_FIRM_MULTISTAGE_REVIEW_WORKFLOW.md`.
- `prop_firm_rule_fact_diff.py`: compares manually transcribed, source-bound facts across daily loss, total drawdown, news, weekend, and position-size/leverage categories. It verifies archived document bytes but cannot validate extraction accuracy or legal meaning. See `docs/MGX_PROP_FIRM_RULE_FACT_COMPARISON.md`.
- Tests: `test_prop_firm_review_workflow.py` and `test_prop_firm_rule_fact_diff.py`; synthetic fixtures only.
- `prop_firm_rule_temporal.py`: deterministic UTC chronology assessment and exact-scope pairwise version/effective-date conflict scan. It does not invent expiry dates absent from the source schema; all outcomes are review-only. See `docs/MGX_PROP_FIRM_RULE_TEMPORAL_VALIDITY.md`.
- Tests: `test_prop_firm_rule_temporal.py`; synthetic fixtures only.
- `prop_firm_rule_change_dossier.py`: binds an audited owner-review package to a structurally validated rule-diff report, adds per-change and full-document human-review checklists, and emits a read-only local dossier. It does not change the review journal or authorize rule activation. See `docs/MGX_PROP_FIRM_RULE_CHANGE_REVIEW_DOSSIER.md`.
- Tests: `test_prop_firm_rule_change_dossier.py`; synthetic package/report fixtures only.

- `prop_firm_source_evidence.py`: local-only archive of manually imported source documents, byte-level SHA-256 verification, traversal/symlink rejection and no-overwrite semantics. Source files and manifests remain outside GitHub; hashes do not prove publisher authenticity.
- Tests: `test_prop_firm_source_evidence.py`, `test_prop_firm_rule_ledger.py`. Workflow: `docs/MGX_PROP_FIRM_SOURCE_EVIDENCE_ARCHIVE.md`.
- Ledger append now requires `--evidence-root`; `content_sha256` must match the archived file bytes. Ledger verification also requires the evidence root in CLI mode and fails if any referenced document is missing or changed.\n\n## Run tests

From repository root:

```bash
python -m unittest discover -s mgx/tests -v
```

## Next integration gates

1. Integrate the governance guard at every sensitive application boundary and add route/worker/broker bypass tests.
2. Persist approvals and audit events in an authenticated, append-only store.
3. Persist forecasts before outcomes; use append-only corrections and evaluate calibration with adequate samples.
4. Add scenario runners using historical or clearly labeled synthetic fixtures.
5. Select a permitted data provider only after reviewing terms, coverage, quotas and jurisdiction.
6. Extend OB/trendline tests with multi-timeframe data, gaps, session boundaries, parameter sensitivity, out-of-sample and frozen holdout evaluation.
7. Gate analysis runs on data-quality review; never silently interpolate missing candles or delete outliers.
8. Keep all agents research-only and all order permissions disabled.
9. Integrate the 12-department operating model into real application workflows only after role identity, audit logging and bypass tests exist.
10. Implement durable queues, idempotent workers, per-hall quotas, observability and load tests only after runtime, cost and data-source approvals.
11. Integrate Central Brain synthesis with authenticated role identities, protected dossier persistence, immutable ledger anchoring and end-to-end veto/bypass tests before production use.
12. Connect the memory graph to the protected event ledger only after source identity, content-hash anchoring, retention and restore policies are implemented.
13. Provision council identities and activate research councils only after separation-of-duties, reviewer independence and lifecycle audit tests pass.
14. Connect decision/evidence registry to authenticated source storage, signed actor identity and independently anchored ledger checkpoints before production use.
15. Integrate `authority.py` at every API, worker, dashboard and export boundary; add authenticated principal mapping, deny-by-default integration tests and cross-role bypass tests before production use.
16. Validate `trusted_assistants.py` in CI; provision no agent runtime until each identity, tool scope, secret boundary and audit path is verified.

No credentials, network calls, paid subscriptions, external services or live orders are used by this package.

Financial advisory governance and legacy retirement plan: `docs/MGX_FINANCIAL_ADVISORY_AND_LEGACY_RATIONALIZATION.md`.

## Critical approval boundary remediation

See `docs/MGX_CRITICAL_APPROVAL_BOUNDARY_REMEDIATION_2026-12-04.md`. Caller-supplied approval booleans and self-asserted reviewer roles can no longer produce owner-gated authorization or an APPROVED registry state. Production identity/authentication and end-to-end boundary integration remain outstanding.

Structural baseline test: `python -m unittest mgx.tests.test_organization -v`.

## Financial Market Ecosystem v2

- `financial_market_ecosystem.py`: seven-institution target blueprint, twelve-hall taxonomy and twenty cross-cutting control domains.
- `tests/test_financial_market_ecosystem.py`: structural contract tests. This is target architecture, not deployed market infrastructure.
- Full charter: `docs/MGX_FINANCIAL_MARKET_ECOSYSTEM_V2.md`.

## Governance & Financial Intelligence Control Plane — Phase 1

- `governance_control_plane.py`: 14 cross-cutting capability blueprints covering global risk, world intelligence, forensics, liquidity, asset lifecycle, research library, scenario simulation, strategy competition, executive intelligence, recovery, model risk, data provenance, counterparty intelligence and portfolio command.
- Enforces role-scoped research capabilities, coordinator/veto separation, AI non-approval/non-execution, fail-closed sensitive actions, veto priority, evidence and data-quality gates, and distinct proposer/reviewer/approver/executor identities.
- `tests/test_governance_control_plane.py`: deterministic policy and separation-of-duties tests.
- Charter: `docs/MGX_GOVERNANCE_FINANCIAL_INTELLIGENCE_CONTROL_PLANE.md`.
- These are structural service contracts only. Identity authentication, signed approval tokens, API/worker/UI/EA integration, protected production storage, real data providers and live execution remain unimplemented. Live orders and sensitive actions remain denied.


## Phase 2 — Offline Financial Intelligence Services

- `phase2_services.py`: asset lifecycle state machine with hash-chained transitions and three activation gates; gross portfolio exposure aggregation; deterministic scenario shocks; transparent spread/commission/slippage/impact estimates; model-risk lifecycle with independent review and shadow-only ceiling; append-only provenance-first research catalogue.
- `tests/test_phase2_services.py`: regression tests for lifecycle safety, gross exposure, scenario arithmetic, execution-cost math, model validation and research provenance.
- Charter: `docs/MGX_PHASE2_OFFLINE_FINANCIAL_INTELLIGENCE_SERVICES.md`.
- All services are deterministic and offline. No external market feed, broker, account, hosted database, payment, custody, settlement, order route or live model is enabled. Production persistence, authenticated identities, source adapters and end-to-end UI/API/EA integration remain separate gates.


- `prop_firm_owner_review_audit.py`: independent structural audit of a generated local owner-review JSON package; checks checksum, field allowlist, decision/status consistency, evidence summary and false-only authorization flags. It does not re-verify source documents or authenticate the owner. CLI: `python -m mgx.prop_firm_owner_review_audit --package ./local-evidence/owner-review-package.json`.
- Tests: `test_prop_firm_owner_review_audit.py`; synthetic package tampering and invariant tests only. See `docs/MGX_PROP_FIRM_OWNER_REVIEW_PACKAGE_AUDIT.md`.

- `prop_firm_temporal_review_dossier.py`: binds the change dossier to temporal and pairwise-conflict evidence; both current and candidate snapshot version/hash/timestamps must match the comparison; future-effective or conflicting evidence blocks progression. Tests: `test_prop_firm_temporal_review_dossier.py`.


## MT5 financial export evidence

- `mt5_export_evidence.py`: archives the exact original MT5 export bytes locally with SHA-256, byte size, account/server/currency, operator-supplied date range/timezone/export time, operator label and normalization mapping version. No overwrite, normalization, broker contact or authenticity/completeness claim.
- `tests/test_mt5_export_evidence.py`: synthetic tests for exact-byte preservation, manifest scope, tampering, traversal, metadata validation and no-overwrite.
- Workflow and limitations: `docs/MT5_RAW_EXPORT_EVIDENCE_INTAKE.md`. Raw account evidence and manifests remain local; do not commit them to GitHub.


## MT5 normalized-export provenance

- `mt5_normalization_evidence.py`: archives the normalized CSV separately, links it to a verified raw-export manifest, and records the normalized SHA-256/size, raw manifest/hash, account scope, period, timezone, mapping version, transformation description, operator label and transformation time.
- `verify_normalized_mt5_export` verifies both raw and normalized bytes, manifest linkage and scope consistency. It deliberately leaves broker authenticity, source completeness and mapping accuracy unverified.
- `mt5_financial_reconcile.py` accepts optional `--normalization-evidence-root` and `--normalization-manifest`; when supplied, it rejects a broker CSV that differs from the archived normalized bytes and includes the raw-to-normalized provenance in the report.
- Tests: `python -m unittest mgx.tests.test_mt5_normalization_evidence mgx.tests.test_mt5_financial_reconcile -v`.
- Full operator workflow: `docs/MT5_RAW_EXPORT_EVIDENCE_INTAKE.md`. Evidence files remain local; do not commit account exports or manifests.


## MT5 independent export difference review

- `mt5_export_diff_review_dossier.py` converts a validated independent-export diff into one pending human-review item per added, removed, or changed Deal ticket. It binds the diff hash, declared account/server/currency/period scope, both raw and normalized evidence hashes, manifest references and mapping versions.
- Identical exports still require scope acknowledgement. Completeness, publisher authenticity and difference cause remain unverified/not inferred. Reviewer identity and decisions are not authenticated or persisted.
- The dossier is offline and read-only; it cannot mutate the financial ledger, activate rules or authorize execution. Tests use synthetic fixtures only. See `docs/MGX_MT5_EXPORT_DIFF_REVIEW_DOSSIER.md`.


## MT5 export review decision ledger

- `mt5_review_decision_ledger.py` appends one decision per item from a hash-verified export-difference review dossier to a local JSONL SHA-256 chain. Each event binds the dossier hash, item ID, decision, reviewer label, UTC timestamp, rationale and evidence references.
- `verify` checks sequence, dossier scope, item membership, event hashes and duplicate decisions. Reviewer labels remain self-asserted and are not authenticated; the chain is tamper-evident, not immutable.
- Decisions do not alter the financial ledger, activate rules or authorize execution. Single local writer; synthetic tests only. See `docs/MGX_MT5_REVIEW_DECISION_LEDGER.md`.


## MT5 export review status report

- `mt5_review_status_report.py` builds a read-only itemized status report from a hash-validated export-difference dossier and its decision JSONL ledger. It carries forward the source-diff hash, exact account/server/currency/period/timezone scope and raw/normalized evidence manifests. It reads the ledger once and verifies and renders that same snapshot; decision-event safety flags must remain false. It distinguishes pending items from recorded decisions and reports decision counts and ledger verification metadata.
- A fully decided review is not proof of source authenticity or export completeness. Invalid or tampered decision ledgers are rejected. No financial history mutation, rule activation or execution is permitted. See `docs/MGX_MT5_REVIEW_STATUS_REPORT.md`.


- MT5 review decision events explicitly identify reviewer decisions as unauthenticated assertions, mark operator-supplied evidence references as unverified, and declare their effect as review-only with no financial-ledger mutation. Status reports preserve these boundaries; synthetic tests only.
