# MGX Zero-to-Hundred Engineering Audit — 2026-12-07

## Audit basis

- Repository: `hidooch980/forex-auto-trrea`
- Audited work branch: `mgx/unified-research-pipeline-and-audit-v1`
- Audited revision: `b60caed4e850901572ca2bbe3f364c8c3bed72b4`
- PR: #66, Draft, not merged.
- CI on the audited documentation snapshot `cd67b6c1420eab1bfea44404c1fd0056ec52c125` (code baseline `fa3ed5047a329c6140db9de900ecda2939be8837`): Python checks, MGX Registry Tests, and MGX Broker Intelligence Tests all completed successfully for both push and pull-request events.
- CI verifies deterministic source-level and simulated tests. It does not prove a live provider, terminal, broker account, deployment, or production operation.

## Latest security and branch-state addendum — 2026-12-07

- The local Control Center login throttle now groups IPv6 privacy addresses by /64; IPv4 remains exact-address keyed. It uses the ASGI peer address and does not trust arbitrary forwarded-IP headers.
- Additional regression tests cover IPv6 subnet grouping and IPv4 exact-address separation.
- Exact code baseline fa3ed5047a329c6140db9de900ecda2939be8837: all four CI runs passed (push and pull-request Python checks, MGX Registry Tests, and MGX Broker Intelligence Tests).
- Python CI on that code baseline: 723 MGX tests and 69 Control Center tests passed; compilation and the remaining named test steps passed.
- Documentation snapshot cd67b6c1420eab1bfea44404c1fd0056ec52c125: push and pull-request Python checks plus both MGX suites all passed.
- PR66 remains Draft and unmerged. Compared with main, its branch is diverged: 407 commits ahead, 2 behind, 100 changed files; 52 pull requests remain open.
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
| P1 | Cross-module integration | PR66 connects persisted technical research, account guard, ranking and final audit records | Consolidated canonical branch, full integration regression after approved merges |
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
- Live order execution remains denied for every role. No broker connection, deployment, merge, paid service, or public publishing is authorized by this audit.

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
