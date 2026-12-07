# MGX Structural Audit & Finalization Report

**Audit date:** 2026-12-05  
**Repository:** `hidooch980/forex-auto-trrea`  
**Audited branch:** `mgx/provider-batch-integrated-v1`  
**Audited commit:** `c3ae109ad041c4507b2dfb87317496f9a942652a`  
**Current PR:** [#34](https://github.com/hidooch980/forex-auto-trrea/pull/34) — open, Draft, not merged  
**Audit result:** Source and CI audit passed for the reviewed scope; production/operational acceptance is not established.

## 1. Executive outcome

The current MGX source stack has a coherent offline research foundation: GFIMAC evidence contracts, MIEDS research scanning, DST-safe session definitions, persistent source registry/health history, one integrated local SQLite store, verified local backup/restore, authenticated control-center source management, and provider-neutral batch validation/persistence/replay.

The latest provider-batch work is integrated into the canonical `MGXIntegratedStore`; the competing `MGXLocalStore` implementation from PR29–PR31 is not adopted as a second runtime or source of truth.

The reviewed PR #34 exact head has three successful pull-request CI workflows:
- Python checks — run `47487405300`, 41 steps, success.
- MGX Registry Tests — run `47487405244`, 7 steps, success.
- MGX Broker Intelligence Tests — run `47487405251`, 7 steps, success.

The Python suite log reports **499 tests passed**. Registry and Broker Intelligence workflow logs also report 499 tests passed. These are CI results, not a local MT5 terminal test or a production service verification.

## 2. Canonical component audit

| Domain | Canonical owner | Audit disposition | Important boundary |
|---|---|---|---|
| Global evidence and source fusion | `mgx/gfimac.py` | CI-tested contracts | No connected providers; evidence fusion is not a trade signal |
| Opportunity research | `mgx/mieds.py` | CI-tested scanner and gates | Research ranking only; no order instruction |
| Session calendar | `mgx/session_calendar.py` | CI-tested IANA/DST handling | Holiday inputs are caller-supplied; no official calendar feed or broker-clock mapping |
| Persistent source registry | `mgx/source_health.py` | CI-tested append-only revision/observation chain | Observations are supplied by an operator/caller, not automatic probes |
| Integrated persistence | `mgx/integrated_store.py` | CI-tested one-file integration | Two append-only chains share SQLite but are not a distributed/cross-domain transaction |
| Provider contracts | `mgx/provider_adapter.py` | CI-tested deterministic validation | No HTTP client, credentials, polling, scheduler or active adapter |
| Control-center source API | `apps/control_center/backend/app.py` | CI-tested authenticated routes | Local management API; no hosted deployment or live feed |
| Research decision policy | `mgx/financial_intelligence_architecture.py` | CI-tested policy gate | Produces human-review disposition only; never authorizes orders |
| Account/prop protection | `mgx/account_survival.py` | CI-tested guard contracts | No broker account snapshot or prop-firm API is connected |
| MT5 EA | `mt5/Experts/MGX_Risk_Manager.mq5` | Source safety checks in CI | No MetaEditor compile, Strategy Tester run, demo account test or device verification established here |

## 3. Data path and control boundaries

The implemented offline path is:

1. Admin registers a reviewed source revision.
2. An authorized caller supplies a normalized `ProviderBatch`.
3. Provider batch validation checks exact request identity, source revision, rights basis, coverage, category, market scope, timestamp ordering, quality, freshness, completeness and duplicate record IDs.
4. Only complete accepted batches are appended to the existing Phase 3 journal as `market_data_batch`.
5. Historical replay is bounded by the requested `as_of_utc` and the source revision known at that time.
6. Persisted records are passed through GFIMAC with the registry and health snapshot owned by the integrated store.
7. MIEDS uses the store-managed source-health map and caller-supplied session context when a session gate is required.
8. Risk/prop vetoes retain precedence. Research decisions remain human-review only.

### Verified safeguards

- Missing/unreviewed/disabled/stale/future/failed/conflicted evidence is not promoted as valid.
- Batch persistence does not create a source-health success observation and does not mark a provider connected.
- Later source revisions and later-recorded batches are excluded from historical replay.
- The journal rejects a recorded time earlier than batch receive or record processing time.
- The integrated backup verifier checks SQLite integrity, both journal chains and append-only triggers; restore does not overwrite an existing destination.
- The control API explicitly reports zero connected providers, no live data and no automatic provider checks.
- No BUY/SELL/order endpoint or live execution permission is introduced.

## 4. Pull-request and branch reconciliation

Snapshot obtained from GitHub during this audit:

| PR | State | Base → head | Audit note |
|---|---|---|---|
| #20 | Merged | main foundation | GFIMAC base is merged |
| #21 | Merged | GFIMAC → instrument registry | Instrument registry/replay work merged |
| #22 | Open Draft | main → session calendar | Same head commit as PR #23 |
| #23 | Open Draft | main → session calendar | Duplicate implementation/head of PR #22 |
| #24 | Open Draft | main → session/GFIMAC integration | Canonical session integration parent for PR #25 |
| #25 | Open Draft | #24 → source health | Persistent source-health registry |
| #26 | Closed, not merged | #24 → alternate source registry | Historical alternate implementation; do not treat as canonical |
| #27 | Open Draft | #25 → GFIMAC health gate | Separate GFIMAC gate branch |
| #28 | Open Draft | #25 → MIEDS health gate | MIEDS health gate; parent of PR #32 |
| #29 | Open Draft | #28 → local-store backup | Competing `MGXLocalStore` line |
| #30 | Open Draft | #29 → provider adapter contract | Competing local-store adapter line |
| #31 | Open Draft | #30 → provider batch persistence | Competing local-store batch line |
| #32 | Open Draft | #28 → integrated store/backup | Canonical one-file integrated store |
| #33 | Open Draft | #32 → control-center API | Source management API |
| #34 | Open Draft | #33 → provider batch integration | Canonical provider batch persistence/replay |

### Required owner-controlled PR actions

No PR was merged or closed during this audit. Before release, the repository owner must explicitly approve a PR disposition plan:
- Choose PR #24 → #25 → #28 → #32 → #33 → #34 as the candidate integration stack, after reviewing each base/head and required checks.
- Decide whether PR #27 contains any non-duplicated GFIMAC change worth porting into the chosen stack; do not merge parallel stacks blindly.
- Resolve duplicate PR #22/#23 by retaining one canonical record and closing/relabeling the duplicate only after verifying no unique commits.
- Keep PR #29–#31 as historical/alternate work unless a unique change is deliberately ported; do not merge their competing local store.
- PR #26 is closed and unmerged; retain as historical unless owner requests further reconciliation.
- Do not merge stacked PRs in arbitrary order. A parent merge changes the base assumptions and requires refreshed CI on each child.

## 5. Outstanding operational requirements

These are not code-only tasks and cannot honestly be marked complete by GitHub CI:

1. **Live data:** Select and approve real providers, legal rights, costs, coverage and credentials; implement provider-specific read-only adapters; test real timestamps, outages and rate limits.
2. **Continuous monitoring:** Choose a permitted always-on runtime/scheduler. GitHub Actions is CI, not a continuous market-data service.
3. **Credential security:** Add a reviewed secret-management model and least-privilege credentials before provider integration.
4. **Source-health automation:** A provider fetcher must produce verifiable health observations; manual operator reports must remain visibly distinct.
5. **Session correctness:** Add approved exchange/broker holiday sources and broker-server-time mapping for each venue.
6. **External resilience:** Add protected off-device backups, independent hash/checkpoint anchoring and scheduled restore drills.
7. **Identity and approval:** Add trusted identity, MFA, signed scoped approval, replay protection and independent veto identity before sensitive actions.
8. **Strategy validation:** Use licensed/trusted historical data, realistic spread/commission/swap/funding/slippage/impact, walk-forward and frozen out-of-sample tests, leakage controls and independent review.
9. **MT5 validation:** Compile the exact EA with MetaEditor, run Strategy Tester, demo-account, restart/reconnect and risk-limit tests; retain exact artifact hashes and logs.
10. **Production security:** Threat model, dependency/SBOM review, secret scan, API authorization/CSRF tests, backup restore drill and incident/kill-switch exercise.

## 6. Release gate

The current status is **CI-tested offline research foundation — not production-ready**.

Release blockers:
- Provider connected: **No**
- Live market data available: **No**
- Continuous monitor/scheduler: **No**
- Trusted MFA/signed approval workflow: **No**
- Off-device immutable backup/checkpoint: **No**
- Broker account connected: **No**
- MetaEditor/MT5 terminal tested: **No**
- Production verified: **No**
- Live execution enabled: **No**

The system must continue to fail closed. No performance, provider connectivity, execution capability or production readiness may be inferred from architecture documents or CI success.

## 7. Progress accounting method

Progress percentages are engineering estimates, not provider coverage or production certification. They must be reported after every subsequent code/documentation change. Planned role contracts, unconnected providers, untested runtime dependencies and live operations receive no completed-implementation credit.

For this audit snapshot, the overall MGX estimate remains **62%**. The project is substantially implemented as an offline research and governance foundation, while operational readiness remains low because the external runtime, live providers, broker/MT5 validation, trusted approvals and protected external recovery are not available.


---

## 8. Follow-up audit addendum — 2026-12-08

This section supersedes the historical PR snapshot and progress estimate above for the current main branch. Earlier sections are retained as a dated audit record.

**Current main commit:** `d7079e4e4c7654a7d97ce9671a2eef0fc91537e3`  
**Operating profile:** GitHub source/CI + local Windows MT5; $0/month; no hosting, paid feed, always-on service or live-order activation.

### Verified mainline changes since the historical snapshot

| PR | Result | Verified effect |
|---|---|---|
| #124 | Merged | Local zero-cost operations runbook; local-only Control Center and MT5 workflow documented |
| #125 | Merged | MetaEditor helper compiles unique staging copies; preserves existing EX5 files and prior build artifacts/logs |
| #126 | Merged | GFIMAC source-health matrix tests: missing, unobserved, unreviewed, stale, failed, future, disabled, unknown and falsely asserted live states fail closed |
| #127 | Merged | Regression tests prevent destructive local compile behavior from returning |
| #128 | Merged | Runbook and MT5 README document unique, non-overwriting local build outputs |
| #129 | Merged | Immutable action pins refreshed for active MGX Python, MT5, Broker Intelligence and Registry workflows |

### Exact validation evidence

- PR #125 head CI run `47917636056`: success.
- PR #126 head CI run `47918375719`: success, 51/51 steps.
- PR #127 head CI run `47918602868`: success, 51/51 steps.
- PR #128 head CI run `47918867506`: success, 51/51 steps.
- PR #129 head CI run `47919093184`: success, 51/51 steps.
- Current main commit `d7079e4e4c7654a7d97ce9671a2eef0fc91537e3`:
  - Python checks run `47919281111`: success, 51/51 steps.
  - MT5 source validation run `47919281174`: success, 9/9 steps.

These validate repository source, Python contracts, CI packaging and static MT5 safety contracts. They do **not** validate MetaEditor compilation, EX5 execution, Strategy Tester results, broker demo behavior or a live runtime.

### PR and backlog reconciliation

- Historical legacy PRs #1 (retired Master Brain/bridge), #6 (old web bridge), and #91 (stale Android release/security stack) were closed as superseded or outside the active standalone MT5 scope.
- PRs #93/#94 were superseded by current-main action pin refresh in #129.
- Android-only dependency/action PRs #95/#97/#98/#100 were closed as outside the current product scope; the Android APK workflow is not part of MGX operational acceptance.
- PR #99 was closed without merge because its proposed multi-platform NumPy hashes failed the repository's deterministic Linux x86_64 / CPython 3.11 wheelhouse lock verification.
- PRs #120/#121 were closed as superseded by the canonical GFIMAC health gate and its replacement test matrix in #126.
- No stale or failed PR was merged merely to clear the queue.

### Current calibrated progress estimate

These are engineering estimates, not measured production completeness:

| Workstream | Estimate | Evidence / limitation |
|---|---:|---|
| Architecture and contracts | 92% | Canonical offline architecture documented; external integrations intentionally absent |
| Source implementation | 97% | Broad offline modules and MT5 source present; MQL5 compiler/runtime remains unverified |
| Security and fail-closed governance | 99% | Static contracts, source-health gates and risk controls; no independent operational security sign-off |
| Integration | 99% | Offline Python research/evidence pipeline and local import path; no live provider or EA research adapter |
| Automated CI and source audit | 99% | Current main Python and MT5 source workflows passed on exact main commit |
| Operational readiness | 12% | Requires user's Windows/MT5 environment, local Control Center bootstrap, MetaEditor compile, Strategy Tester, demo and recovery evidence |
| **Overall MGX** | **83%** | Offline research/source stack is near completion; real-world operational gates dominate remaining work |

### Remaining gates — ordered by dependency

1. **Windows commissioning:** run the local setup on the user's Windows workstation; bootstrap Control Center on `127.0.0.1`; preserve local credentials and database.
2. **MetaEditor compilation:** compile all four MQL5 sources using the non-destructive helper; retain zero-error logs, reviewed warnings, EX5 hashes and manifests.
3. **MT5 Strategy Tester:** test realistic spread, commission, swap, slippage, netting/hedging, partial fills, ambiguous retcodes, concurrency, restart and daily rollover.
4. **Demo forward validation:** demo-only test with new entries disabled initially; verify local collector CSV, importer, timestamp/quality rejection and evidence-bound WAIT/NO TRADE.
5. **Recovery and backup:** exercise restart/crash recovery, risk-state restore, local backup/restore and manual lock-recovery procedure; independently review risk calculations.
6. **Independent security/risk review:** review source, state persistence, account/Magic/broker scoping, approval boundaries, supply chain and operational threat model.
7. **Optional live-data/runtime expansion:** only after a separate approval that changes the $0/month and local-only constraints. No paid provider, hosting, remote scheduler or live account is enabled by this audit.

**Release disposition:** MGX is a CI-validated offline research and local-MT5 source package. It is not 100% operational, not production-verified and not online as an always-on service. Live order entry remains disabled. No percentage increase is awarded for planned, documented or untested capabilities.


---

## 9. Follow-up audit addendum — 2026-12-08 (PR #138–#140)

**Current main commit at this addendum:** `ab0a9c81bde905964a1a6791afa1b14215f2a3d4`  
**Operating profile:** local Windows + MT5; GitHub source/CI; $0/month; no hosting, paid provider or live-order activation.

### Verified changes

| PR | Result | Verified effect |
|---|---|---|
| #138 | Merged | Missing/unavailable accepted-deal history now marks EA state unhealthy and emits an audit event; entries remain fail-closed. |
| #139 | Merged | Missing, invalid or non-finite initial position-risk baseline marks EA unhealthy; OnTick entry gate blocks new entries. |
| #140 | Merged | Regression tests cover partial-fill acceptance and per-position risk mapping, cross-chart entry-lock ownership/CAS release, and fail-closed daily rollover-lock behavior. |

### Exact CI evidence

- PR #139 exact head `6f6c9fc41be496f908f303522b4868b23930de24`:
  - Python checks run `47927655215`: success, 51/51 steps.
  - MT5 EA Source Validation run `47927655506`: success.
- Main after PR #139 merge, commit `3b8102952e1322216eee7295db8345be4fbdcdb0`:
  - Python checks run `47927838605`: success, 51/51 steps.
  - MT5 EA Source Validation run `47927838825`: success.
- PR #140 exact head `3ec7bdd83e389dba2e63ae257b76ce21260a02a9`:
  - Python checks run `47929372415`: success, 51/51 steps.
  - MT5 EA Source Validation run `47929372356`: success.
- PR #140 merge commit: `ab0a9c81bde905964a1a6791afa1b14215f2a3d4`.

These checks validate source-level contracts and offline Python tests. They do not simulate broker partial fills, multi-chart races, process crashes or MT5 account-state restoration.

### Updated release gates

1. Windows workstation commissioning and local Control Center bootstrap.
2. Compile the four MQL5 sources with MetaEditor; retain logs, reviewed warnings, EX5 outputs and SHA-256 manifests.
3. Run MT5 Strategy Tester scenarios: partial fills, multiple hedged positions, ambiguous retcodes, spread/slippage/commission/swap, concurrent charts, terminal restart and day rollover.
4. Demo-only forward validation, with new entries disabled initially; validate collector/importer and evidence-quality rejection.
5. Exercise backup/restore and crash/restart recovery; retain risk-state and lock-recovery evidence.
6. Independent risk/security review before any release decision.

**Progress accounting:** no percentage increase is awarded for these added source tests because operational gates remain unexecuted. The current estimate remains 83% overall and 12% operational readiness. Production verification and live execution remain disabled.


---

## 10. Follow-up data-freshness and Stage-A safety audit

This addendum records additional regression coverage for the existing MIEDS quote-validation boundary. It does not claim that a live provider, news feed, MetaEditor compiler or MT5 runtime has been connected.

### Data and market-analysis controls reviewed

- The MT5 CSV importer accepts only schema v2, the MT5 terminal source label, supported capture modes and Forex calculation modes; it rejects unsupported columns, duplicate headers, malformed rows, crossed quotes, invalid timestamps and untrusted identity fields.
- Importer rows are idempotently journaled with a stable row digest. Rejected rows retain a reason and digest rather than raw hostile input.
- The MIEDS journal bridge requires a verified Phase 3 hash-chain journal, explicit broker-server/symbol-to-contract mapping, explicit rights basis, source version, evaluation timestamp and maximum age.
- MIEDS validates both source-generation time and receive time. It rejects stale observations, receive times in the future, generation times later than receive times, incomplete observations and invalid source/contract evidence.
- Multi-timeframe assessment preserves conflicts, rejects unfinished candles and future observations, and reports missing required timeframes as insufficient data.
- Opportunity scanning requires source-health evidence and explicit trigger/session context. Risk and prop vetoes retain precedence. The final decision layer does not issue trade instructions.

### Additional regression tests in this change

- A quote whose receive timestamp is later than the evaluation clock is rejected.
- A quote whose source-generation timestamp is later than its receive timestamp is rejected.
- Boolean and negative freshness ceilings are rejected rather than silently coerced.

These are deterministic unit tests; they are not proof of provider clock correctness or market-data accuracy.

### Stage-A technical safety boundary reviewed

- `MGX_EXECUTION_BUILD_ENABLED` remains a compile-time `false`.
- New entries remain disabled by default through independent input gates.
- Position modification/close and entry mutation paths remain behind the Stage-A execution lock.
- Risk state, daily rollover, broker/account/Magic scoping, initial-risk baseline and history-unavailable paths have source-level regression coverage.
- The MT5 collector is read-only and the importer is local; neither establishes a connected live feed.
- CI source validation does not compile MQL5 to EX5 and does not simulate broker fills, terminal restarts, concurrency or Strategy Tester behavior.

### Remaining limitations — not safe to mark complete

1. **Coverage:** the active local collector is Forex-only and depends on the symbols present in the user's MT5 Market Watch. It is not a universal all-assets feed.
2. **News:** no verified news provider or local news ingestion pipeline is connected. News-driven analysis must remain unavailable/WAIT until source, timestamp, licensing and provenance are verified.
3. **Chart geometry:** chart-line/structure primitives are research-only and partial; complete drawing-family coverage and full strategy/risk wiring remain outstanding.
4. **Operations:** local Windows commissioning, MetaEditor compilation, MT5 Strategy Tester, demo forward run, restart/recovery drill and independent risk/security sign-off remain unexecuted.
5. **Availability:** a local-only system stops when the workstation or MT5 terminal stops; no 24/7 service is claimed.

**Release disposition remains unchanged:** local zero-cost research preparation only; no live provider, broker account, external account-data transmission or live-order permission. No progress percentage is increased by test additions alone.


---

## 11. Follow-up audit — PR #143 to #145

**Operating profile unchanged:** local Windows + MT5, GitHub source/CI, $0/month, no hosting, no paid provider, no live-order activation.

### Merged changes and exact CI evidence

| PR | Merge result | Change | Exact-head CI |
|---|---|---|---|
| #143 | Merged | MIEDS quote freshness regression coverage for future receive times, generation/receive clock inversion and invalid freshness ceilings | Run `47942507565` — success, 97 steps |
| #144 | Merged | Geometry validation hardening; volume-confirmed breakout requires matching explicit volume semantics; malformed line equations, baselines and pivots rejected | Run `47943945190` — success, 97 steps |
| #145 | Merged | Source-scoped news deduplication; conflicting payloads for the same identity quarantined; malformed non-object rows counted invalid | Run `47944066261` — success, 97 steps |

### Scope and remaining boundaries

- MIEDS and geometry remain research-only. The geometry engine still lacks full Fibonacci, channel, order-block, FVG, full retest/failure lifecycle, renderer and complete strategy call-site wiring.
- News analysis remains an offline lexicon baseline. Deduplication reduces repeated weighting and identity collisions; it does not authenticate publishers, validate factual claims, prove licensing or provide affected-symbol attribution.
- No live news provider or network adapter was enabled. No sample news is represented as live.
- The EA compile-time execution lock remains false; no broker account or order path is activated.
- Exact-head CI is source/unit-test evidence only. MetaEditor EX5 compilation, MT5 Strategy Tester, demo forward validation, terminal restart/recovery and independent release sign-off remain local gates.

**Progress accounting remains unchanged:** overall 83%; operational readiness 12%. The merged source-level improvements do not justify increasing operational readiness or claiming production verification.



---

## 12. Follow-up audit — operational acceptance and CI/package hardening (PR #147–#149)

**Current main commit after these merges:** `d30b3b31b68c714764e52d4677c1057b66e2ce90`  
**Operating profile unchanged:** local Windows + MT5, GitHub source/CI, $0/month, no hosting, no paid provider, no remote scheduler, no live-order activation.

### Merged changes and exact-head CI evidence

| PR | Result | Change | Exact-head CI |
|---|---|---|---|
| #147 | Merged | Added local operational acceptance record covering source identity, Control Center, four-file MetaEditor compile, Strategy Tester, demo, backup/recovery and independent risk/security review | Run `47945250832` — success, 97 steps |
| #148 | Merged | Geometry score input hardening: ScoreEvidence type and penalties are validated before missing-evidence return; malformed penalty regression cases added | Run `47945517480` — success, 97 steps |
| #149 | Merged | Python CI source-verification ZIP now includes both MT5 Experts, both risk-state scripts, risk-state threat model and corresponding reset/initializer/compile/release-scope tests | Run `47945596923` — success, 97 steps |

### Additional review findings

- PR #148 closes a fail-open validation gap in the descriptive geometry scoring helper: malformed penalties could previously bypass validation when another score dimension was missing. The score remains research-only and does not become a probability or execution instruction.
- PR #149 aligns the Python CI source artifact with the dedicated MT5 source package. The package now includes the drawdown-reset utility and its safety contract evidence; this is source packaging, not an EX5 build.
- PR #147 is an operator evidence template only. Its checkboxes are not proof that local commissioning has occurred.
- PR #142 was closed without merge because its audit snapshot was stale and superseded by later canonical audit addenda. No source implementation was lost.

### Verification boundary and remaining blockers

Exact-head Python CI passed for all three PRs. After PR #149 merged, mainline MT5 EA Source Validation run `47945734534` also completed successfully. Mainline Python push checks were still running when this addendum was prepared; no Python mainline success is claimed here. Neither source validation nor Python CI compiles MQL5 to EX5 or executes MT5.

Still not performed and therefore not accepted:
1. Local Windows Control Center commissioning and secure first-admin bootstrap.
2. MetaEditor compile of all four MQL5 files with zero errors and reviewed warnings.
3. MT5 Strategy Tester on supported broker specifications, including realistic costs, fills, partial fills, concurrency, restart and rollover.
4. Demo forward run and evidence-backed collector/importer operation.
5. Local backup/restore and terminal crash/restart recovery drill.
6. Independent risk/security sign-off.

The local collector remains Forex-only and Market-Watch dependent. News has no verified live provider; news-dependent decisions must remain WAIT / unavailable. Full Fibonacci, channels, order blocks, FVG, complete retest/failure lifecycle, renderer and full strategy wiring remain incomplete. Local mode is not 24/7.

**Progress accounting remains unchanged:** overall **83%**; operational readiness **12%**. The merged code/documentation changes improve source correctness and acceptance evidence, but do not satisfy the external/local operational gates. Stage A execution remains locked; no live orders are enabled.



---

## 13. Follow-up audit — geometry and news conflict hardening (PR #151–#152)

**Current main commit after these merges:** `6f7a8648764c8718dd3b3f855dc3f2fe031a27e8`  
**Operating profile unchanged:** local Windows + MT5, GitHub source/CI, $0/month, no hosting, no paid provider, no remote scheduler, no live-order activation.

### Merged changes and exact-head CI evidence

| PR | Result | Change | Exact-head CI |
|---|---|---|---|
| #151 | Merged | Geometry input boundaries: reject non-candle objects with domain errors; require non-empty volume semantics; validate symbol/timeframe and tolerance types/ranges | Python checks `47946189539` — success; Registry Tests `47946189506` — success; Broker Intelligence Tests `47946189542` — success |
| #152 | Merged | News identity groups are resolved before sentiment aggregation; every variant of a conflicting source-scoped identity is quarantined, independent of input order; missing source does not create a shared deduplication namespace | Python checks `47946333777` — success, 97 steps |

### Review notes

- PR #151 strengthens malformed-input handling in research geometry. It does not add Fibonacci, channels, FVG, order blocks, full retest lifecycle, renderer or strategy wiring.
- PR #152 removes input-order privilege from conflicting news records: a conflict no longer leaves the first payload contributing sentiment. The offline lexicon remains a baseline only; no source authentication, factual verification, live news provider or symbol-mapping validation is implied.
- Missing source identity disables deduplication for that record; it does not certify the publisher.
- These PRs change research validation only and do not enable trading or external data transmission.

### Verification boundary

The exact-head CI evidence above is successful. A post-merge push CI run for current main was not yet returned by the workflow query when this audit note was prepared. Do not treat exact-head PR CI as proof of MetaEditor compilation, EX5 output, MT5 Strategy Tester, demo forward performance, local Control Center commissioning or restart/recovery.

Still outstanding:
1. Windows local Control Center commissioning.
2. MetaEditor compile of all four MQL5 sources with zero errors and reviewed warnings.
3. MT5 Strategy Tester, including costs, slippage, partial fills, rejection paths, mutexes and rollover.
4. Demo forward run with source and data-quality evidence.
5. Local backup/restore and terminal restart/recovery drill.
6. Independent risk/security sign-off.
7. Full geometry tool-family implementation and strategy/UI integration.
8. Verified news provider and source/symbol/licensing controls; until separately approved and validated, news-dependent decisions remain WAIT / unavailable.

**Progress accounting remains unchanged:** overall **83%**; operational readiness **12%**. Stage A execution remains locked; no live orders are enabled.



---

## 14. Mainline reconciliation and current status — 2026-12-08

**Verified mainline revision before this documentation refresh:** `5f56521daf8e80d42b1c769e1563fcfad8843234`.

### PR reconciliation

| PR | State | Scope |
|---|---|---|
| #150 | Merged | Audit addendum for PR #147–#149 |
| #151 | Merged | Chart-geometry input-boundary validation |
| #152 | Merged | Order-independent quarantine of every conflicting news identity variant |
| #153 | Merged | Audit addendum for PR #151–#152 |

Repository queries at this check returned no open pull requests and no open issues. Numerous historical feature and remediation branches remain in the repository; they were not deleted or rewritten during this refresh because branch deletion/rewriting is destructive and their archival value has not been reviewed.

### Latest mainline CI evidence

- Mainline Python checks run `47946623326` (run #2858), associated with `5f56521daf8e80d42b1c769e1563fcfad8843234`: **completed successfully**.
- PR #153 documentation-head Python CI run `47946497876`: **completed successfully** (97 steps).
- Mainline Python checks after PR #152, runs `47946493044` and `47946459983`: **completed successfully**.
- This is Python/source-contract evidence. It is not MQL5 compilation, EX5 generation, Strategy Tester, demo forward, or operational acceptance.

### Current implementation boundaries

- Geometry input validation and descriptive scoring safeguards have improved, but full Fibonacci, channel, order-block, FVG, lifecycle/renderer and complete strategy/risk wiring remain incomplete.
- News identity collisions are quarantined independent of input order. The analyzer is still an offline lexicon baseline; it does not authenticate publishers, validate factual claims, prove data rights, or map news reliably to every affected instrument. No live news feed is connected.
- Local collector remains read-only, Forex-only and Market-Watch dependent. It is not an all-market feed or a full tick tape.
- Role/desk blueprints and council contracts are not evidence of 24 live autonomous agents. No connected broker, external account data transmission, live market/news provider or always-on scheduler is active.
- Stage A execution remains locked; new entries remain disabled by default. No live order capability is approved.

### Operational acceptance remains outstanding

1. Local Windows Control Center commissioning and localhost-only security checks.
2. MetaEditor compilation of all four MQL5 sources with zero errors and reviewed warnings.
3. MT5 Strategy Tester with broker contract data, spread, commissions, swap, slippage, partial fills, rejection, concurrency, rollover and recovery cases.
4. Demo forward validation with reproducible data and source provenance.
5. Local database/risk-state backup and restore, plus terminal restart/crash-recovery drills.
6. Independent risk/security review and explicit owner acceptance.

**Progress estimate remains unchanged:** overall 83%; architecture 92%; technical implementation 98%; security 99%; integration 99%; automated tests/audit 99%; operational readiness 12%. These are engineering estimates, not measured completion scores. No percentage is increased solely by documentation or source-test changes.

**Operating model remains unchanged:** local Windows + MT5, GitHub for source/CI/artifacts, monthly cost ceiling $0. No hosting, paid provider, remote scheduler, live account connection or live-order enablement was introduced.


---

## 15. Local live quote reporting — PR #155 (2026-12-08)

**Mainline after merge:** `038dc944983ffbcb63445bd23855789639b123aa`.

### Delivered
- `mgx/live_reports.py`: integrity-checked, freshness-aware latest-quote snapshot from validated Phase 3 `market_data_quote` events.
- `mgx/live_report_watch.py`: local polling process that reads the MT5 collector CSV after a stable-size observation, imports appended rows, maintains a local checkpoint and atomically refreshes a JSON report.
- `mgx/live_report_cli.py`: one-shot local JSON report.
- `apps/control_center/backend/app.py`: authenticated `GET /api/mgx/live-report?max_age_seconds=30`.
- Tests: `mgx/tests/test_live_reports.py`.
- Runbook, README and TITAN data architecture updated with Windows setup and explicit coverage limits.

### Exact-head CI evidence
- Python checks `47947756110` — success.
- MGX Broker Intelligence Tests `47947755997` — success.
- MGX Registry Tests `47947756015` — success.
- Push-triggered Python checks `47947710535` — success.

### Honest capability boundary
This is the first operational report-refresh path, not a fully live analytical terminal. It reports latest validated MT5 quotes, Bid/Ask, derived mid, spread, source/receive timestamps, age, freshness and rejected-event counts. It does not derive candle history or claim trend, support/resistance, chart lines, Fibonacci, order blocks, FVG, volatility regime, news impact or account-specific risk from a single quote. Those domains remain `NOT_ASSESSED` / unavailable until their own evidence pipelines are connected.

The watcher is a local process and has not been started on the user's Windows device. No actual market quote or user account data was received during this GitHub task. The endpoint returns `execution_allowed=false` and `trade_signal=NO_TRADE`; no order functions, remote provider, hosting or costs were added.

**Progress estimate unchanged:** overall 83%; operational readiness 12%. Local commissioning, MetaEditor compile, MT5 Strategy Tester, demo forward, restart/recovery and independent risk/security acceptance remain outstanding.
