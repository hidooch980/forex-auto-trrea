# MGX Zero-to-Hundred Engineering Audit — 2026-12-07

## Audit basis

- Repository: `hidooch980/forex-auto-trrea`
- Canonical branch: `main`
- Audited revision: `9c1312515c69baaf23637a44144c07a05266d3db` (PR75 merge)
- Consolidation: PR74 merged as `9d50a5a609d9deb134e419dbd294061a62ff1a8d`; PR75 merged as `9c1312515c69baaf23637a44144c07a05266d3db`.
- Exact main push CI run #47739326676 completed successfully; Python compilation and every named MGX, risk, data, broker, EA source-contract and Control Center test step succeeded.
- PR66 is superseded and closed unmerged; its accepted work was reconciled through PR74/75. The account-guard finalization time-order check and regression test are present on main.
- CI verifies deterministic source-level and simulated tests. It does not prove a live provider, terminal, broker account, deployment, or production operation.

## Latest security and branch-state addendum — 2026-12-07

- The local Control Center login throttle now groups IPv6 privacy addresses by /64; IPv4 remains exact-address keyed. It uses the ASGI peer address and does not trust arbitrary forwarded-IP headers.
- Additional regression tests cover IPv6 subnet grouping and IPv4 exact-address separation.
- PR74/75 are merged. The only open PRs returned by the repository audit are PR1 and PR6; both remain Draft, divergent from current main, and explicitly blocked from merge due to an unapproved external MT5 data destination. PR1 also contains broad legacy modules; PR6 is stacked on PR1.
- Mainline remains the canonical source of truth; old feature branches are not assumed integrated.
- No trusted IdP/MFA, live data provider, continuous scheduler, broker account feed, external backup/hash anchor, MT5 terminal verification, production deployment or independent security acceptance has been supplied or activated. These remain hard blockers, not code-completion tasks that can be honestly marked done in GitHub-only CI.

## Ranked work plan

| Priority | Workstream | Verified source state | Remaining completion evidence |
|---|---|---|---|
| P0 | Durable persistence and recovery | SQLite journal and source registry use explicit first-time bootstrap; normal startup refuses missing/empty/invalid stores; append-only and restart regression tests pass | Independent off-device backup and externally anchored anti-rollback evidence |
| P0 | Identity and security | Password hashing, opaque sessions, CSRF checks, route role guards, fail-closed missing auth DB, independent IP/account login throttles, restrictive POSIX DB permissions, bounded session TTL | MFA, independently verified owner-approval workflow, deployment-grade secret management and TLS verification |
| P0 | Real market data | MT5 local CSV intake, strict collector schema/source checks, quote validation, persisted provenance, OHLCV quality gates and strict news timestamp/impact checks | Approved live provider adapter, server-side polling/scheduler, real source probes, operational freshness monitoring |
| P0 | Account and broker connectivity | Offline account/prop rules, account twin, portfolio risk and trade permission gates exist; broker handoff remains disabled | Real broker account snapshots, terminal/device validation, independently verified account/rules data |
| P1 | Analysis engines | Pivot/trendline/support-resistance, ATR/RSI/Fibonacci/cumulative-window VWAP, multi-timeframe confluence, news evidence mapping, structural hypotheses and a deterministic validated-strategy selector exist | Full engine implementations and validation; Monte Carlo sampler, adaptive regime model, session VWAP/volume-profile/Gann/Andrews coverage where required; calibrated model evaluation |
| P1 | Research ranking and final gate | Persisted ranking, cost completeness checks, Account Guard lineage and final research audit links exist; human review required and execution denied | Real-data walk-forward/OOS evidence, calibrated expectancy, independently reproducible validation and trusted reviewer identity |
| P1 | Cross-module integration | PR74/75 integrate persisted technical research, Account Survival, ranking and final audit records on main; account-guard chronology is enforced | Continue source-level gap closure and exact-head regression after each change |
| P1 | Quality assurance | Exact-revision CI suites pass; regression tests cover restart, integrity, RBAC, data quality, risk, ranking and API boundaries | MT5 MetaEditor compile, terminal/device tests, external restore drill, performance/load/security penetration tests |
| P0 | Operational readiness | Readiness assessor is fail-closed and defines eight required operational gates | Evidence for all eight gates, human sign-off and independent production review |

## Eight production gates

The production readiness assessor requires evidence for all of the following:

1. Live market-data provider.
2. Persistent data scheduler.
3. Broker account snapshot.
4. Identity and MFA.
5. External backup and hash anchor.
6. MT5 compile and terminal test.
7. Market backtest and fill simulation.
8. Operational Control Center.

The assessor never grants production or execution authority by itself. Missing or invalid evidence keeps the result `PRODUCTION_BLOCKED`.

## Important implementation boundaries

- `mgx/provider_adapter.py` is a normalization and validation contract. It explicitly performs no network I/O, polling, scheduling, credential handling, or provider API calls.
- `mgx/market_data_ingest.py` imports local MT5 CSV files. It is not a live feed daemon.
- Source-health observations reported by a caller are not proof that the server independently contacted a provider.
- The local SQLite hash chain is not an independent external anti-rollback anchor.
- News sentiment is a transparent lexicon baseline, not a trained or calibrated NLP model.
- Financial-engine contracts marked PARTIAL or NOT_IMPLEMENTED must not be presented as complete autonomous engines.
- Account, strategy, and research gates are offline/source-level until verified external account and market data are connected.
- Live order execution remains denied for every role. No broker connection, deployment, paid service, or public publishing is authorized. PR74/75 are already merged; further merges require separate review and explicit authorization.

## Change record in this audit cycle

- Phase 3 journal and source registry: explicit bootstrap separated from normal open; missing/empty/schema-deficient stores fail closed.
- Control Center startup: empty-store bootstrap requires explicit environment opt-in; CI tests use isolated temporary databases.
- Authentication: missing auth database fails closed; schema is checked before WAL mutation; sessions are opaque and CSRF-protected; login throttling covers IP, account and pair dimensions; database permissions and session TTL are bounded.
- MT5 CSV ingestion: schema version, source label, capture mode, symbol, broker identity, calculation mode and tick flags are validated.
- OHLCV quality: non-finite/boolean volume and spread values and invalid policy parameters are rejected.
- News analysis: naive/future timestamps and unknown impact classifications are excluded; malformed metadata is counted separately from stale/undated articles.
- Strategy selection: added a deterministic selector requiring matching immutable strategy version, PASS_FOR_HUMAN_REVIEW validation, frozen-holdout metrics, regime match, account/prop guard pass and risk-budget fit; it returns human-review nominations only and is included in CI.

## Completion rule

A workstream may be marked complete only when its required source changes, exact-revision CI, integration tests, and applicable external evidence are present. Documentation, role blueprints, passing unit tests, or a mergeable Draft PR alone do not establish production completion.


## Re-audit addendum — mainline consolidation and readiness validator defect

- Mainline at audit time: `9c1312515c69baaf23637a44144c07a05266d3db`.
- PR74 and PR75 are merged. PR66 is superseded and closed unmerged; do not revive its divergent branch.
- The account-guard reference resolver on main rejects finalization timestamps earlier than the guard decision (`account_guard_finalization_precedes_decision`), and the corresponding regression test is present in `mgx/tests/test_technical_research_pipeline.py`.
- Mainline CI run #47739326676 (push event) completed successfully: compile plus all named test steps passed, including EA source-contract, durable journal, backup/restore, geometry, strategy validation/selector, offline fill simulator, technical and financial research, Account Survival, GFIMAC, MIEDS, OMNIBRAIN, broker governance, risk, data pipeline and Control Center suites.
- The repository's only open PRs in this audit were PR1 and PR6. Both are Draft and blocked: they retain an unapproved hard-coded external MT5 bridge destination that sends account data. PR6 is stacked on the legacy PR1 branch. Neither is safe to merge wholesale.
- A source audit found that `assess_production_readiness` silently ignored unknown gate names when all required gates were otherwise supplied, and malformed unhashable gate names could raise an incidental TypeError. The remediation branch adds fail-closed unknown-gate handling and typed errors, with regression tests for unknown gates, malformed names and non-iterable evidence.
- Operational production status remains `PRODUCTION_BLOCKED` until all eight gates have real, current, independently reviewable evidence. CI and caller-supplied evidence references do not establish provider connectivity, MFA, broker account authenticity, external backup anchoring, MT5 terminal validation or deployment readiness.


## Re-audit addendum — two-stage completion policy (2026-12-07)

### Canonical mainline and reviewed work

- PR76 is merged to `main` as `1648aaf928927525b1060fc35d936021021f0970`; exact main push CI run #47760000690 passed all 48 workflow steps.
- PR74 and PR75 remain the accepted consolidation path. PR66 remains superseded and closed unmerged.
- PR1 and PR6 remain unsafe legacy drafts because their MT5 bridge sends account data to a fixed, unapproved external endpoint. Do not merge either branch wholesale.
- PR77 (`mgx/mt5-local-collector-package-hardening-v1`) is a Draft, unmerged branch based on the PR76 mainline. Its code head `fc1f47db485ff9638300236e178082462732b1e3` passed the MT5 source validation, full Python checks, registry tests and broker-intelligence tests. The source artifact is a ZIP, not a compiled EX5.
- PR77's subsequent release-gate documentation update is commit `8390ef5803740e16d31e0b49f6e87536ae0bd886`; its exact-head Python workflow was queued at the time of this addendum. Do not attribute the previous code-head test result to a later code change; this latest commit changes documentation only.
- PR77 remains unmerged. No MetaEditor compile, EX5 output, Strategy Tester report, broker demo forward test or production verification is available.

### Stage A — offline core completion (the immediate 100% target)

The immediate completion target is the complete offline/source-level MGX core, without requiring VPS, domain, paid APIs, remote runtime or broker account access. A module is complete only when it has:
1. an explicit implementation status (implemented, partial, contract-only, blocked or deferred);
2. typed inputs/outputs and validated provenance/freshness where applicable;
3. a documented integration path and clear ownership;
4. fail-closed behavior for missing, stale, malformed or contradictory evidence;
5. regression and integration tests on the exact final revision;
6. an audit trail, operator guidance and known limitations;
7. no claim of autonomous execution where only role contracts or decision blueprints exist.

Stage A includes the local EA source package, local market-data collector/importer, offline risk and account guardrails, deterministic research pipelines, test suites and reproducible documentation. New entries remain disabled by default; live order execution remains denied until separate operational acceptance.

### Stage B — incremental infrastructure and operational enablement (deferred)

Add only when explicitly approved and practically available:
1. MetaEditor compile, EX5 artifact and checksum.
2. Local Strategy Tester with realistic spread, commission, swap and slippage assumptions; frozen holdout and out-of-sample review.
3. Broker demo forward test including netting/hedging, partial fills, rejection, restart, disconnect, stop-level and emergency-pause cases.
4. Approved live market-data provider and persistent scheduler.
5. Authenticated broker account snapshots, MFA and account isolation.
6. External backup plus independently anchored anti-rollback evidence.
7. Operational Control Center, monitoring, incident response and restore drill.
8. Independent risk/security review and explicit owner acceptance.

Stage A reaching 100% must never be reported as Stage B completion, production readiness or authorization to trade.

### Progress reporting rule

Report progress separately for Stage A offline core, Stage B operational readiness, mainline integration and any open PR branch. A documentation-only change does not increase implementation completion. Passing GitHub CI does not substitute for MetaEditor, terminal, broker-demo or production evidence.


## Re-audit addendum — MT5 risk and collector hardening (2026-12-07)

### PR77 exact-head evidence

- PR77 latest tested code/test head: `2f827787ad2753662f4939bd7bfdfd2d2ad1c7cd`; PR remains Draft and unmerged.
- Exact-head GitHub checks passed: Python project checks #47776580883, MT5 source validation #47776581181, MGX Registry #47776581169 and MGX Broker Intelligence #47776580864.
- Source artifact from the identical EA source revision (code commit `3691c4bc99b9115be1416f34d94aae44f143b794`) has SHA-256 `384fc4a895fb040be23e1d8b05c3bd2573aa4252bbb57a731dcb18ce83e0c658`; this is a source ZIP, not an EX5.
- PR77 remains unmerged. The current source changes are not MetaEditor-compiled or terminal-tested.

### Additional source defects found and addressed

1. Initial risk baseline is bound to the exact deal's `DEAL_POSITION_ID`; latest-position guessing was removed.
2. Missing-risk sentinel is preserved. Exit/partial-close deals cannot reconstruct R from a potentially tightened current stop.
3. Daily risk lock is persisted in terminal Global Variables and synchronized across charts sharing account and Magic Number.
4. Shared equity peak is synchronized monotonically across those chart instances.
5. Quote validity and spread are rechecked at the order-send boundary, after earlier signal-stage checks.
6. Collector receive time is serialized as ISO-8601 UTC to match the Python importer contract.
7. Collector validates the existing CSV header before append and refuses incompatible legacy headers rather than silently shifting columns.
8. Regression tests cover the added guards and schema/timestamp contracts.

### Remaining limitations

- GitHub CI source checks do not compile MQL5. MetaEditor, Strategy Tester and broker demo forward tests remain unavailable and required.
- The EA remains a baseline EMA/RSI/ATR strategy and local risk manager, not a fully connected runtime adapter for every MGX research engine.
- Market Watch symbols other than the chart symbol are timer-sampled; this is not a complete tick tape.
- Live data provider, scheduler, broker account integration, external backup/hash anchor, identity/MFA, operational Control Center and independent production review remain deferred Stage B infrastructure.
- Live order execution remains disabled by default; PR77 has not been merged or promoted.

### Completion accounting

The passing checks increase confidence in the exact source revision but do not close external validation gates or establish 100% offline-core completion. Stage A must still include full engine inventory, typed integration paths, source-level implementation status, fail-closed behavior, regression/integration coverage and documented ownership. Stage B remains separate.


### Final PR77 documentation revision and exact-head checks

- Latest documentation head at this audit update: `f35bf3fc8f1760cfddc9ed003850fb451002cbe6`; EA source code remains unchanged from tested code revision `3691c4bc99b9115be1416f34d94aae44f143b794`.
- Exact PR-head checks on preceding complete audit head `197973acb33192c662c7267c62bb331242c697cc) all passed: Python #47776818745, MT5 source validation #47776818740, Registry #47776818725, Broker Intelligence #47776818719; push Python #47776810235 also passed.
- The latest commits after `197973ac` update only README and release-gate evidence; they do not modify executable source or tests. Their exact-head CI is pending and must be checked before declaring the documentation revision fully verified.
- PR77 remains Draft and unmerged. No automatic merge or live enablement has occurred.

## PR77 latest source hardening addendum — 2026-12-07

The MT5 risk-state expiry issue has been addressed at source level. Durable local snapshot, account/Magic/broker scoping, checksum validation, exclusive cross-chart file lock, temp-file replacement, expiry recovery, monotonic peak merge, and fail-closed missing/corrupt-state handling are implemented with source-contract regression tests. First-time initialization is separated into an explicit operator-run script that requires an account-specific confirmation phrase, manual historical-peak value and defaults the daily lock to enabled.

The PR's latest source/test revision passed the four PR workflows (Python checks, MT5 source validation, Registry tests and Broker Intelligence tests); push Python checks also passed. The PR's Checks tab remains authoritative after any subsequent documentation-only commits. This does not constitute MQL5 compilation, terminal runtime verification, Strategy Tester evidence, broker demo validation or production readiness. PR77 remains Draft and unmerged until final exact-head checks and review are complete. New entries remain disabled by default.

## Final PR77 mainline result — 2026-12-07

PR77 was squash-merged to main as `93f7075d392a2f9d5cbda4613a5ac074a885376d`. The exact merge-commit main push Python checks (#47784441613) and MT5 source validation (#47784441315) both passed. The source artifact is a ZIP with SHA-256 `dd2de151901bc2f1dbd76bfc93fd788822fdc32551ddcdc9e144ca244b159a28`, not a compiled EX5. Earlier statements in this audit describing PR77 as Draft/unmerged are superseded by this addendum.

The merge establishes source-level durable risk-state handling only. MQL5 compilation, real terminal file-lock/restart/long-shutdown tests, Strategy Tester, broker demo forward testing, external backup/anti-rollback anchoring, independent production review and production verification remain outstanding. Live order entry remains disabled by default.
