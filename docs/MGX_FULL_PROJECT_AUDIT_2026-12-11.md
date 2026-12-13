# MGX Full Project Audit — 2026-12-11

## Audit scope and evidence boundary

Repository: `hidooch980/forex-auto-trrea`  
Working branch: `feature/mgx-unified-structure-2026-12-10`  
Audited code checkpoint: `ca50ec6eaf2b5da4993dc2a7cb45b9d97caaae89`  
Documentation correction after that code checkpoint: `b6eccb9d03743e8bad7fd504e1e6bd2eb5a78acd`  
PR: #245 — open, Draft, unmerged.

This is a repository/source/CI audit, not an independent penetration test, MetaEditor compile, terminal test, broker demo, or production certification. CI statuses below are snapshots for the named exact commits and must not be generalized to later commits without rerunning.

Repository tree snapshot contained 542 tracked files: 357 Python files, 173 test-related paths, 6 MQL5 source/header files, 8 GitHub Actions workflows and 130 Markdown files. Counts are inventory indicators, not coverage percentages.

## Executive verdict

**Status: NOT PRODUCTION READY; RESEARCH / SOURCE-VALIDATION STAGE ONLY.**

The project has a substantial deterministic research, evidence, risk-veto and local audit codebase. It does not yet have a verified live market-data connection, authenticated end-to-end EA-to-MGX transport, MetaEditor-compiled EA, broker demo evidence, signed production desktop/mobile artifacts, or independent release audit.

All execution controls remain disabled. No order, release, deployment, paid service or external hosting action is authorized by this audit.

## 1. Architecture and unified core

### Verified in source

- Unified Python namespace is `mgx/`; the legacy top-level `modules/` namespace is absent. The unified-structure tests check that Python imports do not refer to the removed namespace.
- The canonical orchestration boundary is `mgx/orchestrator.py`; registered capability composition is in `mgx/capability_adapters.py`.
- The current capability composition includes seven bindings, including separate portfolio-risk and behavior-risk veto capabilities.
- Central Brain / Think Tank code is deterministic evidence synthesis and role contracts. Its own module documentation explicitly says it does not instantiate AI agents, fetch data, predict profit, approve capital deployment or execute orders.
- MIEDS/GFIMAC integration is a typed research/evidence path. Evidence quality, freshness, source health, conflicts and independent risk vetoes can block or defer research.
- Phase 3 is a local SQLite append-only evidence journal with a hash chain and idempotency checks.

### Limitations

- Specialist names/roles are blueprints and deterministic code contracts, not proof of independently running autonomous AI agents or independent model inference.
- Phase 3 `actor_ref` is caller-supplied attribution, not authenticated identity or approval.
- Local hash chaining does not by itself provide an external monotonic checkpoint or anti-rollback protection.
- A single in-process core is implemented; distributed runtime, authenticated remote agent transport and production service orchestration are not evidenced.

## 2. Trading and execution safety

### Verified in source

- MQL5 EA declares `MGX_EXECUTION_BUILD_ENABLED=false`.
- `InpStartEnabled=false` and `InpAllowNewEntries=false` are the defaults.
- Entry submission is guarded by the compile-time false constant and additional runtime, terminal, account, pause and drawdown checks.
- Position management returns immediately while the compile-time execution flag is false.
- The current OnTick path reports that the MGX command channel is not implemented and returns without invoking local signal generation, entries, break-even or trailing management.
- Python orchestration and research result contracts keep `execution_allowed=false`; human review is required.
- The EA source contains broker order API calls (Buy/Sell and residual-order cancellation) behind the disabled execution path. Their presence in source is not proof of live trading capability; the build lock must remain false.

### Residual risks / required proof

- Source-text tests cannot prove actual terminal behavior or compiler semantics. MetaEditor compile and target-terminal verification are still mandatory before any future execution-stage review.
- No authenticated MGX command channel connects the Python core to the EA.
- Do not change any execution lock as part of routine maintenance.

## 3. Data sources and live connectivity

- The source registry contains 25 candidate providers; entries default to `NOT_CONFIGURED`.
- The bounded public-source probe covers four public samples (World Bank, GDELT, ECB and CFTC TFF). A probe is connectivity/reporting evidence only; it does not promote source status, ingest research signals or authorize trading.
- The scheduled source-probe workflow runs only from the default branch. The current Draft PR does not establish an active scheduled live-source service.
- No verified live FX quote feed, licensed news feed, broker account feed or account reconciliation is established by this source audit.
- Current canonical market intake remains operator-supplied/local MT5 data and manually staged research context. External source candidates require rights, terms, coverage, freshness, lineage and jurisdiction review before integration.

**Conclusion:** 0 of 25 catalogue entries are established by this audit as connected and tested. Four providers have bounded probe code, not production ingestion.

## 4. MT5 evidence and local-file integration

### Source-level components present

- Closed OHLC exporter and strict importer.
- Quote importer and market-data intake.
- Deal-evidence CSV reader.
- Order-lifecycle CSV reader and lifecycle transition model.
- Local deal/lifecycle cross-reconciliation.
- RiskState V1/V2/V3 validation, including V3 SHA-256 checksum support.
- RiskState backup filename/scope validator and Phase 3 audit-only backup recorder.
- Five-column EA audit-log importer.

### Important limitations

- EA files remain terminal-local; no automatic upload or authenticated Gateway transport is established.
- Broker/server/terminal labels and source-instance references are not cryptographic source authentication.
- Local-file reconciliation proves consistency between supplied local files, not independent broker truth.
- RiskState checksums detect accidental corruption but do not authenticate the file against a malicious editor.
- Backup filename suffix is `TimeLocal()`, not UTC or authenticated capture time. Byte-for-byte backup comparison protects the reset operation against a bad copy at that moment; it does not prove retention, restore success or anti-rollback.
- Phase 3 records the backup as audit-only evidence. It does not restore, clear a live lock, or grant trading authority.

## 5. Risk, compliance and broker controls

### Verified

- Portfolio and behavior risk guards are separate registered veto capabilities.
- The independent risk gate requires an injected trusted verifier; no production identity verifier is included in this repository package.
- Broker and prop-firm identity/rules are evidence-driven and conservative; unverified identity/rules remain blocked.
- CFTC TFF and BPR importers preserve delayed futures/aggregate scope, unverified rights/provenance and `NO_TRADE` status. They do not infer OTC FX positioning or named-bank positions.
- GFIMAC excludes unverified records from accepted fused evidence.

### Outstanding

- No live broker account snapshot or independently authenticated broker identity.
- No deployed MFA/identity provider or trusted human approval adapter evidenced.
- No independently anchored anti-rollback journal checkpoint.
- No external legal/data-rights review recorded for the candidate provider catalogue.

## 6. Desktop, Android and MT5 build readiness

| Surface | Evidence present | Not yet proven |
|---|---|---|
| Windows Control Center | GitHub Windows engineering build | Production Authenticode signature, user-device install/upgrade, production release |
| Android companion | Debug APK build and Release Kotlin compilation in CI | Signed stable APK, physical-device install/update acceptance |
| MT5 EA | Python/source-contract validation and source packaging | MetaEditor compile, EX5 hash/provenance, Strategy Tester, broker demo |
| Market feeds | Four bounded probe implementations | Production source connection, licensing, continuous freshness/health and ingestion |
| Gateway | Security primitives and design components | Complete named-pipe telemetry transport and end-to-end EA/Core integration |

The MT5 source-validation workflow packages MQL5 source; it does not compile an EX5. The Windows engineering build is not an Authenticode-signed production release. The Android branch CI builds a debug APK and compiles/tests release Kotlin; the signed release is gated separately.

## 7. CI evidence snapshot

### Code checkpoint `ca50ec6eaf2b5da4993dc2a7cb45b9d97caaae89`

- Python checks PR run `48808017895`: SUCCESS.
- MGX Registry run `48808017852`: SUCCESS.
- MGX Broker Intelligence run `48808018041`: SUCCESS.
- MT5 EA Source Validation run `48808017914`: SUCCESS.
- Windows Engineering Build run `48808017918`: SUCCESS; this is an unsigned engineering artifact.
- Android APK run `48808017975`: still in progress at the time of this snapshot.

### Documentation-only correction checkpoint `b6eccb9d03743e8bad7fd504e1e6bd2eb5a78acd`

- MGX Registry run `48808691648`: SUCCESS.
- MGX Broker Intelligence run `48808691820`: SUCCESS.
- MT5 EA Source Validation run `48808691795`: SUCCESS.
- Python checks run `48808691680`: in progress at snapshot.
- Windows Engineering Build run `48808691741`: in progress at snapshot.
- Android APK run `48808691774`: pending at snapshot.

A previous CI failure on the code checkpoint before `ca50ec6` was traced to an invalid test fixture: the changed backup had its pre-reset drawdown lock disabled, so the correct safety validator rejected it before the intended idempotency-conflict assertion. The fixture was corrected to keep the lock set while changing a valid equity-peak value. The exact `ca50ec6` Python, registry, broker and MT5 source checks then passed.

## 8. Documentation consistency

The unified-structure audit found stale paths in `mgx/docs/SOURCE_CATALOG_AND_OFFLINE_INTAKE.md` referring to the removed `modules/` namespace. They were corrected in `b6eccb9` to `mgx/news_ai`, `mgx/broker_directory` and `mgx/ftmo_compliance`.

Older historical tracker documents retain prior PR numbers and checkpoints for history. They must not be mistaken for the current PR #245 state.

## 9. Priority findings and release blockers

| Priority | Finding | Required closure evidence |
|---|---|---|
| P0 — release blocker | No MetaEditor compile or real MT5 terminal verification | Compiler logs, EX5 hash, terminal restart/recovery and fault tests |
| P0 — release blocker | No supervised broker DEMO validation | Reconciled multi-day demo evidence, partial fills/cancel/restart fault scenarios |
| P0 — release blocker | Execution is intentionally disabled | Keep disabled until separate owner authorization and independent review |
| P1 | No authenticated EA-to-MGX Gateway/Core transport | Threat-modelled, mutually authenticated, replay-protected read-only telemetry path |
| P1 | No verified live market/news provider | Rights review, provider contract, credential handling, health/freshness and source-lineage tests |
| P1 | Local journals lack an independent anti-rollback trust anchor | External/independent monotonic checkpoint or documented residual risk with fail-closed recovery |
| P1 | Human identity/approval adapter not deployed | Trusted identity, MFA, separation of duties and auditable approval evidence |
| P2 | Android/Windows stable signed releases not produced | Protected signing environment, verified fingerprints, release artifacts and device tests |
| P2 | Historical tracker documents need a single current index | Clearly identify authoritative current tracker and archive old PR snapshots |

## 10. Overall readiness

This audit does not claim a percentage of the entire project based on file count or number of tests.

The prior MT5 demo gate ledger remains approximately **2.5 / 7 (35.7%)** on its explicitly weighted G0–G6 scale: source review and automated source tests have evidence; MetaEditor compile, Strategy Tester, supervised broker DEMO and independent release audit remain unproven; order lifecycle acceptance remains partial. This is not a production-readiness score.

**Final verdict:** MGX is a substantial research-first source implementation with successful exact-head Python/registry/broker/MT5 source CI on the code checkpoint stated above. It is not a connected live trading system, not a broker-validated EA, and not a signed stable desktop/mobile release.

PR #245 must remain open and Draft pending independent review and user authorization. All execution locks remain disabled.
