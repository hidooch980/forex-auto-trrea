# MGX Completion Roadmap and Exit Gates

Last reviewed: 2026-12-11
Repository: `hidooch980/forex-auto-trrea`
Working branch: `feature/mgx-unified-structure-2026-12-10`
Pull request: #245 (must remain open and Draft until the owner explicitly approves release/merge)

This is the execution control document for completing MGX. A stage is not complete because code exists; it is complete only when its exit gates are evidenced by tests, reviewed artifacts, and the required environment/device validation.

## Architecture reconciliation gate (2026-12-11)

The canonical architecture boundary audit is documented in [MGX Architecture Decision Record — Canonical Boundaries and Reconciliation](MGX_ARCHITECTURE_DECISION_RECORD_2026-12-11.md). The D01–D12 department identity conflict between TITAN v1 and the executable registry is explicitly BLOCKED pending Owner approval. Do not change department IDs, ownership, routing, or persisted evidence labels until that mapping is approved and versioned. Architecture work may continue on non-conflicting boundaries: one MGXCore, typed capabilities, provenance, independent D12 veto, and the fail-closed MT5 boundary.

## Visual intelligence proposal

A renderer-neutral proposal for advanced chart overlays, synchronized multi-timeframe views, decision-flow diagrams, engine dependency graphs, contradiction heatmaps, evidence lineage, replay and risk waterfalls is documented in `docs/MGX_VISUAL_INTELLIGENCE_ORCHESTRATION.md`. This is a design document only; it does not mean a renderer, dashboard UI, or new chart capability has been implemented.

## Non-negotiable operating constraints

- One canonical MGX Core. No parallel decision core, second EA, or broker-side decision authority.
- MT5 EA is a terminal adapter only. The Windows Gateway is a security/transport boundary, not a decision engine.
- Android is a companion/monitoring interface; it does not place orders.
- Research remains read-only. `MGX_EXECUTION_BUILD_ENABLED=false`, `InpStartEnabled=false`, `InpAllowNewEntries=false`, and `execution_allowed=false` remain locked.
- No live/demo orders, fabricated quotes, broker states, market data, source provenance, test results, or deployment claims.
- No VPS, hosting, paid APIs, or external runtime/database/SaaS without separate explicit approval.
- Never put signing keys, passwords, private keys, or credentials in source code, commits, or chat.
- No merge, release publication, or irreversible action without explicit owner approval.

## Stage plan

| Stage | Scope | Exit evidence | Current status |
|---|---|---|---|
| 1. Architecture and infrastructure | Canonical core, capability registry, typed data contracts, durable journal, backups, access control, versioning | Registry invariants; journal integrity and restore tests; threat model; no parallel authority | Partially implemented; continue audit |
| 2. Research intelligence | Market data quality, closed OHLC, chart geometry, indicators, news, macro/calendar, regime, cross-asset, crypto identity/protocol evidence, opportunity scanning | Typed source-bound inputs; point-in-time tests; stale/conflict rejection; reproducible offline research | Partially implemented; no verified live feeds |
| 3. Specialist council and runtime | Watchdog, Skeptic, Chart, Sentiment, News; provider adapters; evidence lineage; contradiction and invalidation checks | Each specialist has a real deterministic or explicitly configured provider; missing provider fails closed; council tests; no fabricated output | Council contract/API and fail-closed provider runtime exist; production provider adapters and provenance verification remain incomplete |
| 4. Account and risk intelligence | Real/demo/prop account profiles, daily/max loss, drawdown, portfolio exposure, behavior limits, independent veto | Independent deterministic risk tests; broker/account identity provenance; account state freshness; fail-closed scenarios | Risk engines exist; broker/account runtime integration remains incomplete |
| 5. MT5 and EA integration | Read-only terminal telemetry, account identity, symbol specs, closed bars, command-channel threat model, lifecycle observer | Source safety tests; protocol versioning; replay/nonce/identity tests; MT5 terminal/device tests; no blocking tick handlers | Source contracts and read-only design exist; live terminal integration/device verification remains incomplete |
| 6. API and data integration | Auth, roles, CSRF, validation, idempotency, conflicts, audit, pagination, recovery | HTTP-level tests for success/400/401/403/409/422/503; route authorization coverage; durable persistence and recovery tests | Expanded HTTP-level auth, CSRF, schema, timestamp and idempotency tests; latest complete run on `ab195d3` passed 1,270 MGX tests plus 101 subtests and 110 Control Center tests plus 27 subtests (29 skipped) |
| 7. Verification and security audit | Unit/integration/security tests, static checks, replay, walk-forward, frozen holdout, backup/restore, adversarial review | All required CI green; independent audit; no critical/high unresolved findings; performance and reproducibility reports | CI is active; a green CI run is not live-market or device verification |
| 8. Android and Windows clients | Companion dashboard, Windows control center, signing, update verification, rollback | Reproducible builds; signed artifacts verified against owner-configured certificates; update/rollback tests; real device/OS validation | Debug APK and Windows engineering build pipelines exist; production signing credentials and device verification are not confirmed |
| 9. Operational readiness and handover | Runbooks, backup/restore, monitoring, recovery, release approvals, version policy | Owner-reviewed release checklist, verified signed artifacts, recovery drill, explicit approval | Not ready for production release |

## Execution order and dependencies

1. Close API and CI regressions first. Keep the hash-locked dependency set unchanged unless a reviewed necessity is demonstrated.
2. Finish data contracts and source lineage before enabling additional research consumers.
3. Build specialist runtime only on real, testable deterministic providers or explicitly configured local models. An unconfigured provider must return unavailable/NO_TRADE, never a synthetic report.
4. Bind account and portfolio risk only to authenticated, fresh account snapshots; user-entered examples remain previews.
5. Keep EA telemetry read-only until a separately versioned and threat-modeled command protocol has replay protection, authenticated peer identity, explicit owner authorization, and complete tests.
6. Complete Android/Windows engineering builds before requesting signing configuration. Signing remains owner-controlled and environment-gated.
7. Do not mark production-ready until terminal/device tests, signing verification, rollback, recovery, and owner acceptance are complete.

## Current verified checkpoint

- Last fully recorded green test checkpoint remains commit `ab195d3`: 1,270 MGX tests plus 101 subtests; Control Center 110 passed, 29 skipped and 27 subtests. This is historical evidence only and does not certify the newer changes listed below.
- A CI compile failure on the newer test branch was traced to test methods appended after the `unittest.main()` guard. The guard was moved to the end of `mgx/tests/test_think_tank.py`; the next CI run is required to verify the repair.
- Central dossier validation now rejects malformed/non-UTC timestamps and non-iterable packet collections; regression tests were added. Dossier synthesis remains research-only.
- The standalone ensemble sandbox now enforces one symbol and timeframe per CSV, timezone-aware timestamps normalized to UTC, unique UTC bar instants, finite positive OHLC and consistent candle ranges. It no longer silently deduplicates bars.
- Forward-horizon labels are explicitly nullable and training converts only labeled rows to integer classes. Chronological train/validation splits purge the forward-label horizon; MLP no longer uses random internal early-stopping splits. Every train/validation/test partition must contain all three classes.
- Candidate model output is staged and replaced with rollback. Promotion validates class order, feature schema, metrics, artifact SHA-256 hashes and requires a trusted application-supplied approval verifier. There is no built-in verifier or automatic promotion. Holdout evaluation verifies artifacts before deserializing them.
- The model risk gate rejects malformed booleans, non-finite values and invalid policy thresholds. Optional ML frameworks are lazy-loaded so data/ensemble/metrics/sequence tests do not require TensorFlow, XGBoost or scikit-learn at import time; unused Pydantic and NumPy dependencies/imports were removed.
- The read-only MT5 adapter requests bar position 1 onward (closed bars only), validates symbol precision and quote values, and has mocked tests proving no order execution path. It does not authenticate a live terminal or establish quote freshness.
- Specialist contracts reject string-coerced confidence values; the provider runtime freezes nested outputs and requires ordered, unique source identifiers.
- The root-level `tests.yml` was removed because it was not an active GitHub Actions workflow and referenced the obsolete `modules/smart_exit` path. The active workflow remains `.github/workflows/ci.yml`.
- `weekly_retrain.py` is documented accurately as a manual checklist, not an automated scheduler. An unused Pydantic dependency and unused dataset metadata constant were removed from the model sandbox.
- Core versus adjacent persistence workflow boundaries are documented in `mgx/README.md`: `MGXCore` is the canonical market-research coordinator; Phase 2/Phase 3 and OMNIBRAIN are bounded persistence/intake workflows, not a second trade-decision core; the ensemble sandbox is not connected to the EA.
- CI for commits after `ab195d3` is not yet complete. Do not treat the newly added tests as passed until the latest head's required checks finish successfully.
- Windows engineering build and Android debug APK succeeded on earlier commits; these are unsigned engineering/debug artifacts. Signed production release remains gated.
- PR #245 remains open, Draft, and unmerged. No live broker connection, live market feed, MT5 terminal/device test, signed production APK/EXE, or production deployment is claimed.


## Android stable-release hardening (2026-12-11)

- The Android Gradle configuration now validates `minimumVersionCode` at configuration time: it must be a positive integer and cannot exceed the current `versionCode`. This prevents a malformed rollback floor from reaching a signed release build.
- The current-head Android workflow completed its PR debug build successfully, but the signed-release job was skipped by design because this is not an approved stable tag reachable from `main`. This is not a Stable APK.
- The signed release pipeline remains configured to require the protected `mgx-production-release` environment, owner-managed Android keystore credentials, the expected signer certificate fingerprint, and a matching RSA update-signing key pair. A release artifact is not verified until the tag-gated job runs and all APK/manifest signature checks pass.
- Do not create a release tag, publish, merge PR #245, or mark Android production-ready without explicit owner approval. Actual Android-device installation/update/rollback validation is still required.


## Status vocabulary

Use only these labels in reports:

- `NOT_IMPLEMENTED`
- `SOURCE_IMPLEMENTED`
- `CI_BUILT`
- `CI_TESTED`
- `ANDROID_DEVICE_TESTED`
- `WINDOWS_DEVICE_TESTED`
- `SERVER_DEPLOYMENT_REQUIRED`
- `PRODUCTION_VERIFIED`
- `BLOCKED`

A build artifact is not a device test. A passing unit or CI test is not a live-data test. An unsigned engineering artifact is not a signed production release.


## Additional engine work (2026-12-11)

The following source modules were added on the working branch. Their status is source implementation only until the current-head CI and downstream integration checks pass:

- `mgx/monte_carlo_lab.py`: seeded single-instrument bootstrap scenarios, explicit per-period cost deduction, terminal-return distribution, VaR/CVaR, loss and drawdown-breach frequencies. A synchronized multi-asset bootstrap path now preserves observed cross-asset row dependence and reports an empirical correlation matrix. It still does not model serial dependence, regime-conditioned sampling, calibrated stress scenarios, or forecast returns. It is not yet a production capability adapter.
- `mgx/market_regime.py`: point-in-time descriptive trend/range/high-volatility/transition labels from closed OHLC bars, with explicit thresholds and rolling-window stability. It is wired into the technical evidence digest when at least 30 closed bars exist. It is heuristic, not a calibrated probability or cross-asset regime model.
- `mgx/independent_risk_gate.py`: independent proposer/reviewer/risk/auditor identity separation, evidence-hash binding, quality/compliance stops, risk veto, and injected signature-verifier interface. The standalone evaluator binds the signed request to the packet id, dataset hash and independent risk-officer identity. It is not yet wired into every research-pipeline call site because a trusted production identity/signature verifier is not integrated. The standalone gate blocks when that verifier is absent; a pass only advances to human review and never approves or enables execution.
- `mgx/breakout_pullback.py`: research-only breakout, fake-breakout, retest/pullback and compact-range candidates; wired into the technical evidence digest. Follow-up classification requires later closed bars and remains descriptive.

Tests added: `mgx/tests/test_monte_carlo_lab.py`, `mgx/tests/test_market_regime.py`, `mgx/tests/test_independent_risk_gate.py`, and `mgx/tests/test_breakout_pullback.py`. Do not mark these CI-tested until all required checks complete on the current head.


## Visual intelligence implementation (2026-12-11)

- Added `mgx/visual_contracts.py`: renderer-neutral `EvidenceLink`, `ChartOverlay`, `ChartViewSpec`, `FlowNode`, `FlowEdge`, and `FlowGraphSpec` contracts.
- Enforces SHA-256 dataset identity, UTC as-of cutoffs, overlay allowlists, bounded JSON-only geometry, evidence-to-overlay references, same-dataset evidence, and no evidence later than the chart cutoff.
- Flow graphs reject self-edges, dangling node/evidence references, duplicate node IDs and cycles. Unknown node state remains explicit; the contract does not convert it to PASS.
- Adds stable chart manifest hashing and tests in `mgx/tests/test_visual_contracts.py`.
- Status: `SOURCE_IMPLEMENTED`; CI result is pending for the current branch head. This is a data-contract foundation only: no renderer, frontend chart, interactive flowchart, live feed or broker connection is implemented by this change.
- Safety: presentation contracts have no execution authority and do not alter the canonical MGX decision or EA command boundary.


## Chart geometry projection (2026-12-11)

- Added `mgx/visual_projection.py` to consume the canonical `ResearchRequest` and typed `MarketResearchContext`, revalidate market-data quality, and project confirmed pivots, trendline candidates, order blocks, breakout/fake-breakout states, retests and ranges into renderer-neutral chart overlays.
- Every overlay references a dataset-bound evidence record; chart generation rejects stale/invalid market snapshots and bars beyond the as-of cutoff.
- Confidence remains `UNSCORED`; annotations are descriptive only and have no trade or execution authority.
- Tests use the actual canonical request/context contracts and cover evidence binding, cutoff rejection and timeframe validation.
- Status: `SOURCE_IMPLEMENTED`; current-head CI pending. No frontend renderer, chart controls, or live market feed is claimed.


## Canonical engine flow projection (2026-12-11)

- Added `mgx/flow_projection.py` to derive a deterministic dependency DAG from exact matches between declared engine outputs and required inputs in `ENGINE_CONTRACTS`.
- Nodes preserve canonical engine IDs, declared inputs/outputs and explicit UNKNOWN runtime status. The static architecture registry is not misrepresented as live telemetry.
- Edges are emitted only for exact declared contract-name matches; no inferred runtime health, timing, provider evidence or execution state is fabricated.
- Tests verify complete engine coverage, exact dependency provenance and deterministic output.
- Status: `SOURCE_IMPLEMENTED`; current-head CI pending. No runtime graph feed or rendered flowchart UI is claimed.


## Multi-timeframe confluence (2026-12-11)

- Added `mgx/multi_timeframe.py` to group price levels from evidence-bound chart projections across distinct timeframes for the same instrument.
- Supported level sources are confirmed pivots, order-block boundaries, breakout boundaries, range boundaries and trendline anchors.
- The report preserves overlay/evidence references, rejects mixed symbols, duplicate timeframes and views after the requested cutoff.
- Cluster membership is a transparent relative-distance rule, not a probability, forecast, trade setup or execution instruction.
- Status: `SOURCE_IMPLEMENTED`; current-head CI pending. No UI, replay engine or live feed is claimed.


## No-lookahead chart replay and ERP dossier validation (2026-12-11)

- Added `mgx/visual_replay.py`: each replay frame is rebuilt from a prefix ending at that frame's closed bar, with its own UTC as-of cutoff. The adapter verifies the evidence record manifest equals the exact prefix and reports zero future-bar access by construction.
- Added deterministic replay tests for prefix-only evidence, repeatability and invalid ranges. This is bar-level structural replay, not tick-accurate broker simulation or a strategy backtest.
- Corrected ERP brain-pipeline validation to pass only the strict agent-output schema into `validate_agent_output`; dossier provenance fields (department, dataset and evidence IDs) remain separately retained. Added explicit approved agent-to-specialist-role mappings and fail-closed rejection for unknown identities.
- CI status for the fix and replay additions: pending on current head. Execution remains disabled.


## Visual-data integrity and confluence audit (2026-12-11)

- Chart projection now runs the canonical OHLC quality validator against the chart's own UTC cutoff and configured age/interval constraints. Invalid OHLC, stale, future, unordered, duplicate or gapped data is rejected rather than annotated.
- Multi-timeframe confluence now admits at most one observation from each timeframe into a cluster, preventing multiple overlays from one timeframe from overweighting the cluster center. Added regression coverage.
- Added projection regression tests for invalid OHLC and out-of-order bars.
- These are source-level controls; CI on the latest head is pending. No rendering UI, live data feed, calibrated confluence probability or trading authority is implied.


## Replay transition audit (2026-12-11)

- Extended the closed-bar replay report with deterministic adjacent-frame overlay diffs: ADDED, REMOVED and MODIFIED.
- Each change records the frame cutoff, stable overlay ID, prior/current status and canonical SHA-256 digests of the previous/current geometry. No future frame is consulted when calculating a transition.
- Added regression coverage for deterministic diffs and newly confirmed chart geometry.
- This remains a descriptive chart-history feature; it is not a strategy backtest, signal generator, renderer, or execution interface. Current-head CI must pass before marking it CI-tested.


## Dependency and ownership map (2026-12-11)

Added [MGX Dependency and Ownership Map](MGX_DEPENDENCY_OWNERSHIP_MAP_2026-12-11.md), based on the executable department registry, six market-hall routing contracts and the single seven-binding MGXCore capability registry. It distinguishes declared routing contracts from active workers/providers and identifies departments without a binding in the current seven-capability core. The map is source-audited; current-head CI and runtime/device validation remain separate gates.



## Department dependency cycle remediation (2026-12-11)

The source audit found a circular D04 Liquidity / D09 Broker Due Diligence dependency. D09 now depends on D12's independent governance boundary for the initial identity/regulatory gate; D04 depends on D09. D09 may consume D04's execution-cost evidence as downstream corroboration, but the initial D04 gate no longer waits for a final D09 review. The department registry validator now rejects dependency cycles, with regression tests for a deliberately cyclic graph and the corrected acyclic relationship. CI on the latest source commit is pending.



## Department I/O contract catalogue (2026-12-11)

Added `mgx/department_io_contracts.py` with versioned 1.0.0 contracts for all 12 departments and `mgx/tests/test_department_io_contracts.py` regression tests. Contracts specify declared input/output field names and outer types, common evidence envelope, fail-closed dispositions and authority boundaries. A consistency validator detects coverage gaps, duplicate/unknown fields, unsupported types and drift from the department registry. This is a specification/consistency layer, not a claim that all 12 departments are running or wired to MGXCore; the current executable core remains seven capability bindings.



## Market-hall routing contract hardening (2026-12-11)

`mgx/market_halls.py` now requires an explicit supplied-data-fields manifest and checks it against each hall's required field set before accepting a research route. It rejects non-UTC/invalid as-of timestamps, malformed or duplicate field/dept manifests, and boolean/negative active-load values. Regression tests cover missing hall fields, non-UTC timestamps and bool active-load. This helper still does not authenticate canonical instrument identity or start workers; those remain separate gates.



## Canonical evidence envelope enforcement (2026-12-11)

The single `MGXCore` now validates every capability's `EvidencePacket` against its declared department contract before it can enter the dossier. The gate requires valid packet/department/specialist/dataset identity, UTC timestamp, non-empty unique source and evidence IDs, immutable limitations, boolean governance flags and PASS quality. Failures are recorded as capability failures and fail closed. Regression tests cover missing source lineage, wrong department, stale quality and core-level rejection. This is common envelope validation, not yet per-department output payload validation. The seven current capability bindings cover six departments; D02, D04, D08, D09, D11 and D12 lack dedicated core bindings (D12 remains an independent control boundary).



## D11 strategy-validation integration (2026-12-11)

The existing offline walk-forward/frozen-holdout validator is now exposed as a D11 capability on the single MGXCore. Its adapter accepts only operator-supplied historical trade outcomes, verifies the report hash, requires a frozen holdout and PASS_FOR_HUMAN_REVIEW disposition, and preserves dataset/source/evidence/report lineage in the D11 packet. Non-pass, leakage, insufficient data and invalid reports fail closed. No price retrieval, fill simulation, strategy tuning, multiple-testing correction or execution is implied. Canonical registry: eight bindings across seven departments; D02/D04/D08/D09 remain unwired.



## D09 broker due-diligence integration (2026-12-11)

The existing provider-neutral broker evidence assessor is now registered as D09 on the canonical MGXCore. Its adapter accepts only operator-supplied broker dossiers, enforces exact assessment/request as-of alignment, invokes the weighted evidence rubric, verifies source/evidence lineage and emits a research-only packet only for RESEARCH_ONLY_CANDIDATE. Hard stops, stale or insufficient evidence, malformed dossiers and every other status fail closed. No live regulator lookup, broker endorsement, account connection or order authority is introduced.

Canonical registry: nine capability bindings across eight departments (D01, D03, D05, D06, D07, D09, D10, D11). D02, D04 and D08 remain unwired; D12 remains independent. CI pending until the current-head workflow completes.



## D04 execution-cost integration (2026-12-11)

The existing offline execution lab is now registered as D04 on the canonical MGXCore. The adapter accepts operator-supplied execution CSV plus dated fee schedules, validates dataset/instrument identity and freshness, requires fee coverage for every observed broker, and preserves source/evidence lineage. It surfaces spread, adverse slippage, fill/reject/requote rates and latency by identical strata. Commission and swap are scenario estimates based on declared lot size and holding duration, not verified account charges. It does not connect to brokers, convert currencies, rank/endorse brokers or authorize orders. Registry now has ten bindings across nine departments; D02 and D08 remain unwired.



## D02 quantitative/statistical integration (2026-12-11)

The frozen out-of-sample statistical adapter is now registered in the single MGXCore. It validates immutable dataset hashes, OOS-only observations across multiple folds, UTC timestamps and source/evidence lineage; produces deterministic bootstrap mean intervals, exact sign-test results with Bonferroni adjustment for the declared trial count, and Monte Carlo tail/drawdown scenarios; and preserves the full report/run hash in evidence. It does not claim calibrated probabilities, model serial dependence/regime shifts, select strategies, or authorize execution. Registry count: eleven bindings across ten departments; D08 remains without a dedicated binding.



## D08 crypto asset research adapter (2026-12-11)

D08 is now represented by an offline, fail-closed capability binding in the canonical MGXCore registry. The adapter requires an operator-supplied registry record, canonical asset ID, network namespace, contract address, dataset, source/evidence lineage, protocol-source IDs, venue IDs and exact UTC as-of match. It rejects ticker-only identity, missing provenance, duplicate IDs and invalid optional concentration metrics. It emits NO_VIEW research evidence and explicitly disclaims live chain/exchange verification, contract security auditing, venue liquidity verification and execution authority. No chain provider or live data source was connected.
