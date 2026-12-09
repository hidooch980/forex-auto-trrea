# MGX Forex / Crypto Research and MetaTrader 5 EA

**Operating model: GitHub-only project repository + local MetaTrader terminal.**

This repository is for source control, documentation, deterministic tests and downloadable source artifacts. It does not require or include a hosted web application, VPS, domain, remote database, cloud trading runtime or paid data API for the standalone MT5 Expert Advisor.

## Verified repository status — 2026-12-08

- Current mainline revision after PR #155: `038dc944983ffbcb63445bd23855789639b123aa`.
- PRs #150–#155 are merged. Repository queries returned no open PRs or issues at this check.
- PR #155 added the local MT5 live-quote report engine, CSV polling watcher, local checkpointing, JSON report output, and authenticated Control Center endpoint `GET /api/mgx/live-report`.
- Exact PR-head CI for #155: Python checks run `47947756110` — success; MGX Broker Intelligence run `47947755997` — success; MGX Registry run `47947756015` — success. The push-triggered Python run `47947710535` also completed successfully on the PR head.
- The report shows only latest validated quotes, Bid/Ask, spread, source/receive timestamps, age and freshness. It explicitly returns `execution_allowed=false` and `trade_signal=NO_TRADE`.
- The local watcher is not running on the user's Windows device yet. No actual user-market quote has been received in this session. A fresh quote report requires the local MT5 collector, watcher, journal and Control Center to be started on Windows.
- Trend, candle patterns, chart lines, Fibonacci, order blocks, FVG, live news and account-risk reports remain unavailable until their own validated inputs are integrated.
- Operational status remains research-only / not locally commissioned. MetaEditor compilation, MT5 Strategy Tester, demo forward, restart/recovery and independent risk/security sign-off remain outstanding.
- Operating boundary remains local Windows + MT5, GitHub source/CI, monthly cost ceiling $0; no hosted runtime, paid provider, broker credential connection or live-order activation.


## Main deliverable: standalone MT5 EA

- Source: `mt5/Experts/MGX_Risk_Manager.mq5`
- Guide: `mt5/README.md`
- Source safety tests: `mt5/tests/test_ea_source.py`
- Offline Strategy Arena: `mt5/strategy_arena.py` and `mt5/docs/STRATEGY_ARENA.md`
- Broker Intelligence: `mgx/brokers.py` and `docs/MGX_BROKER_INTELLIGENCE.md`
- Local MetaEditor build helper: `mt5/scripts/compile_local.ps1`
- GitHub Actions: `.github/workflows/mgx-mt5-ea.yml`

The EA contains a transparent EMA/RSI baseline signal, ATR stop/target, risk-based sizing, same-terminal account+Magic risk aggregation, per-bar duplicate guard, cross-chart mutex, local CSV audit, break-even/trailing management and timed close confirmation. New entries are disabled by default. An offline Strategy Arena compares normalized closed-trade CSVs for research only; it cannot promote or execute strategies. MGX Broker Intelligence evaluates supplied broker/legal-entity evidence, flags hard stops and defines a disabled future MT5 handoff; it has not assessed real brokers or connected accounts.

**Important:** GitHub stores and packages the code; it does not run MetaTrader trades. The EA runs locally inside the user's MT5 terminal. MetaEditor is required to compile the `.mq5` source into an `.ex5` binary. CI source tests are not a MetaEditor compile and are not proof of trading performance.

## Repository areas

- `mt5/`: standalone local MT5 Expert Advisor.
- `mgx/`: provider-neutral asset registry, governance, research intelligence and financial-control service foundations.
- `docs/`: architecture, remediation and governance specifications.
- `modules/` and `apps/`: retained legacy/research components under rationalization; isolated from the standalone EA release and not a hosted production service. Retired the legacy Master Brain, its live-capable EA bridge and duplicate root starter dashboard from the active branch.

## GitHub-only workflow

1. Develop and review source in GitHub branches and pull requests.
2. Run GitHub Actions source-contract tests.
3. Download the source ZIP artifact from a successful Actions run.
4. Compile locally with MetaEditor.
5. Validate in MT5 Strategy Tester and on a demo account.
6. Keep compiled EX5 and demo test evidence versioned or attached to a release only after verifying the exact artifact and build.

## Explicit non-goals

- No VPS, domain, hosted API, remote database or always-on web dashboard is required for the standalone EA.
- No external market/news provider is connected by this EA.
- No invented broker symbols, prices, fills, trader records or performance results.
- No live trading enabled by default.
- No claim of production readiness until compiler, Strategy Tester, demo-account, restart and independent risk/security tests pass.

See `mt5/README.md` for install instructions and the exact implementation boundaries.


### Local live quote reports (new, research-only)

- Report engine: `mgx/live_reports.py`; tests: `mgx/tests/test_live_reports.py`.
- One-shot CLI: `python -m mgx.live_report_cli --journal <local-mgx.sqlite> --max-age-seconds 30`.
- Local polling watcher: `python -m mgx.live_report_watch --csv <MT5-collector.csv> --journal <local-mgx.sqlite> --report <live-report.json> --checkpoint <live-report-checkpoint.json> --poll-seconds 2`.
- Authenticated Control Center endpoint: `GET /api/mgx/live-report?max_age_seconds=30`.
- The report exposes per-symbol Bid/Ask, derived mid, spread, source/receive timestamps, age, freshness and rejected-event counts. It reports `NO_FRESH_QUOTES` when no quote is fresh.
- A quote snapshot is not OHLC history: trend, support/resistance, chart lines, candle patterns, live news and account risk remain `NOT_ASSESSED` / unavailable until validated inputs exist. `trade_signal` is always `NO_TRADE`; `execution_allowed=false`.
- The watcher is a local Windows process, not a cloud service. It reads the shared local collector CSV only after its size is stable across polls, uses a local checkpoint, and stops safely if the CSV shrinks/rotates unexpectedly. Protect its output/checkpoint as local operational data.

- [MGX structural audit and release readiness](docs/MGX_STRUCTURAL_AUDIT_2026-12-05.md): canonical component map, PR reconciliation, CI evidence, operational blockers and release gates.

## MGX Global Financial Intelligence & Market Awareness Center (GFIMAC)

- [GFIMAC architecture](docs/MGX_GLOBAL_FINANCIAL_INTELLIGENCE_MARKET_AWARENESS_CENTER.md): 20 canonical intelligence domains, unified source/data contracts, category-specific freshness, quality states, conflict detection and deterministic evidence fusion.
- Contract implementation: `mgx/gfimac.py`; dedicated tests: `mgx/tests/test_gfimac.py`.
- Canonical instrument/venue/broker-symbol registry and deterministic point-in-time replay: `mgx/instrument_registry.py`; tests: `mgx/tests/test_instrument_registry.py`. These are offline contracts and do not invent instruments or connect providers.
- GFIMAC is an offline evidence layer, not a connected market-data service. It reuses MIEDS, Broker Intelligence, Quant, Portfolio Risk, Account Survival, OMNIBRAIN and the Phase 3 journal as canonical domain owners.
- Provider-neutral request/batch contracts and offline persistence/replay are included in `mgx/provider_adapter.py` and `mgx/integrated_store.py`; no provider-specific network client, licensed live feed, credentials, always-on scheduler, news/COT/options/sentiment collector or live broker connection is active. No live execution permission is created.
- Trading sessions: `mgx/session_calendar.py` provides offline IANA/DST-safe schedules; MIEDS can apply caller-supplied session snapshots as a fail-closed WAIT gate. No official holiday feed, broker clock mapping or live session provider is connected.

## MGX Market Intelligence & Entry Discovery System (MIEDS)

- [MIEDS technical architecture](docs/MGX_MIEDS_MARKET_INTELLIGENCE_ENTRY_DISCOVERY.md): 15 data-collection domains, multi-source contract-aware validation, currency strength, entry mapping, evidence, scoring, lifecycle and 15 council seat contracts.
- Research primitives: `mgx/mieds.py` (including fail-closed quote journal bridge, point-in-time MTF assessment and opportunity scanner); tests: `mgx/tests/test_mieds.py`.
- Reuses existing MT5 quote collector/importer, data-quality, market-structure, chart-geometry, risk, prop, broker, OMNIBRAIN and Phase 3 journal modules. No second feed, geometry, risk ledger or order engine is created.
- `load_quotes_from_phase3_journal` bridges accepted local MT5 quote journal events into MIEDS using explicit broker-symbol/contract/rights mappings; it is not a live feed or daemon.
- Provider adapters and full regime/news/order-flow scanners are not connected by this baseline. Every MIEDS result is research-only; it cannot authorize BUY/SELL execution.
- Integrated MIEDS → GFIMAC → financial research review pipeline: `mgx/research_pipeline.py`; exact evidence/packet identity checks; fail-closed human-review only, never execution. See `docs/MGX_RESEARCH_PIPELINE.md`.

## MGX Advanced Financial Intelligence Architecture

- [Canonical 16-engine architecture](docs/MGX_ADVANCED_FINANCIAL_INTELLIGENCE_ARCHITECTURE.md): integration map, standard research contract, decision pipeline, independent veto precedence, prop-firm rules, adaptive learning safeguards, scenario lab and release gates.
- Contract registry and fail-closed research gate: `mgx/financial_intelligence_architecture.py`; tests: `mgx/tests/test_financial_intelligence_architecture.py`.
- The 16 entries are capability domains, not 16 duplicate runtimes. Existing risk, broker, prop, data-quality, portfolio, research and OMNIBRAIN modules are reused. All results remain research-only and `execution_allowed=false`.

## MGX TITAN — target architecture v1

- [Scalable Intelligence Network & Live FX Data](docs/MGX_TITAN_SCALABLE_INTELLIGENCE_AND_FX_DATA.md): dynamic currency/instrument councils, 36 reusable role blueprints, 11-seat instrument councils, four-role debate, ten shared councils, and a read-only local MT5 FX quote collector with data-quality and provenance gates.
- Read-only MT5 collector source: `mt5/Experts/MGX_TITAN_FX_Collector.mq5`; local importer: `mgx/market_data_ingest.py` and CLI `python -m mgx.import_mt5_quotes`; journal event types: `market_data_quote` and `market_data_rejected`. Source-contract tests: `mt5/tests/test_titan_fx_collector_source.py`; ingestion tests: `mgx/tests/test_market_data_ingest.py`. Other Market Watch symbols are sampled latest quotes; only the attached chart symbol uses OnTick. No order functions or external provider are enabled.

- [MGX TITAN Target Architecture v1](docs/MGX_TITAN_TARGET_ARCHITECTURE_V1.md): canonical end-to-end target operating model. MGX remains the system identity; TITAN is the master architecture; OMNIBRAIN is the central intelligence layer; D12 retains independent veto authority. Includes seven architecture layers, four divisions, 12 departments, six market halls, 24 specialist desks, eight intelligence engines, ten shared services, governance, data/quant/risk/security controls, migration rules and phased acceptance gates.
- TITAN is a target specification, not a claim that every capability is deployed. Live execution remains disabled; identity/MFA, signed approvals, protected off-device backups, real data rights and MT5 runtime validation remain release gates.

## MGX organizational architecture

- [MGX Master Organizational Architecture](docs/MGX_MASTER_ORGANIZATIONAL_ARCHITECTURE.md): canonical four-division command structure, 12-department ownership, independent risk/audit office, shared services, market halls, councils and structural acceptance gates.

## Completion and audit documents

- [MGX MT5 Product Completion Plan](docs/MGX_MT5_PRODUCT_COMPLETION_PLAN.md): module scope, recommended P0/P1/P2 work, release gates and acceptance criteria.
- [MGX MT5 Technical Audit](docs/MGX_MT5_TECHNICAL_AUDIT.md): source-level findings and blockers; not a compile or runtime certification.
- [MGX Broker Intelligence](docs/MGX_BROKER_INTELLIGENCE.md): due-diligence rubric, evidence hierarchy, hard stops and future EA integration contract.

## MGX Financial Market Ecosystem v2

- [Target architecture](docs/MGX_FINANCIAL_MARKET_ECOSYSTEM_V2.md): seven institutions, twelve target market halls, twenty cross-cutting control capabilities and research/simulation-only lifecycle.

## MGX Advanced Chart Geometry Engine
- [Technical specification and release gates](docs/MGX_ADVANCED_CHART_GEOMETRY_ENGINE.md): point-in-time geometry, anti-look-ahead, scoring, breakout classification, strategy routing and explicit implementation-status register.
- Research primitives: `mgx/chart_geometry.py`; tests: `mgx/tests/test_chart_geometry.py`. Current implementation is partial and research-only; full drawing-family coverage, chart UI and complete strategy/risk wiring remain open.

## MGX OMNIBRAIN — Global Think Tank
- Operational coordinator: mgx/omnibrain_runtime.py — evidence-envelope validation, asset-class routing, mandatory risk/security desk inclusion, idempotent research-plan persistence, desk-output intake and forecast-resolution ledger.
- Human-operated task queue: append-only PENDING → IN_PROGRESS/BLOCKED → COMPLETED transitions; completion requires an evidence-backed output. Status counts are shown in the control-center dashboard.
- Control-center APIs and read-only dashboard: /api/mgx/omnibrain/*; CI tests routing, evidence, forecast lifecycle and access controls.

- [OMNIBRAIN operating charter](docs/MGX_OMNIBRAIN_THINK_TANK.md): 24 cross-disciplinary command desks, seven-seat asset councils, four-sided debate, 12-stage research workflow, fail-closed review gates and forecast-calibration controls.
- Runtime contracts: `mgx/omnibrain.py`; tests: `mgx/tests/test_omnibrain.py`.
- OMNIBRAIN reuses the canonical four divisions, 12 departments, six market halls, ten shared services and existing role blueprints. The 24 desks are not extra departments or deployed AI agents.
- Research/simulation/shadow-only. No broker connection, paid provider, hosted runtime or live order permission is added.

## MGX implementation baseline

- [Canonical implementation and integration map](docs/MGX_IMPLEMENTATION_BASELINE.md): source-of-truth component map, safety invariants, CI/runtime boundaries, PR reconciliation and remaining external dependencies.

## MGX Phase 3 — Local Integration & Durable Audit

- [Phase 3 integration](docs/MGX_PHASE3_LOCAL_INTEGRATION.md): local SQLite journal, typed Phase 2 bridge, six-family serialization tests, idempotency and explicit fail-closed readiness.
- Runtime: `mgx/phase3_runtime.py`; verified backup/recovery: `mgx/phase3_backup.py`; typed bridge: `mgx/phase2_journal_bridge.py`; producer façade: `mgx/phase2_orchestrator.py`.
- Tests: `mgx/tests/test_phase3_runtime.py`, `mgx/tests/test_phase2_journal_bridge.py` and `mgx/tests/test_phase2_orchestrator.py` and `mgx/tests/test_phase3_backup.py`.
- This remains a local research persistence boundary. Existing local session/role/CSRF checks gate API writes; MFA, signed owner approvals, automatic application-wide producer rewiring, connected providers and live trading are not enabled.


- **Real & Prop Account Survival Intelligence:** mgx/account_survival.py — account registry, version-pinned risk rules, account digital twin, daily/static/trailing drawdown, cost-aware position sizing, margin checks, payout eligibility, gross multi-account risk, emergency new-order lock, idempotent human-reviewed trade permission decisions and Phase 3 snapshot audit. Offline only; no broker connection or order execution.

## MGX Pre-Trade Financial Decision Council

`mgx/pre_trade_council.py` implements a deterministic, evidence-bound decision workflow for each candidate trade. It requires sixteen distinct specialist opinions, point-in-time sources, disclosed conflicts, a separate independent risk review and at least 12/16 aligned votes with minimum supporting confidence. The four outcomes are READY_FOR_HUMAN_REVIEW, WAIT, NO_TRADE and BLOCKED_BY_RISK. A risk veto cannot be overruled.

Every result keeps `human_approval_required=true` and `execution_allowed=false`. The module is research-only: it does not instantiate sixteen live agents, fetch market/news data, authenticate real identities, persist an immutable ledger, connect to a broker or place orders. The Brier helper supports evaluation of pre-registered forecasts; it is not proof of profitability. See [the council specification](docs/MGX_PRE_TRADE_FINANCIAL_DECISION_COUNCIL_V1.md).

Run the dedicated tests with:

```bash
python -m unittest mgx.tests.test_pre_trade_council -v
```


## MGX Live Market Room

- [Live Market Room scope and roadmap](docs/MGX_LIVE_MARKET_ROOM.md).
- The local Control Center adds a read-only **تالار تحلیل لحظه‌ای** page using the existing authenticated `GET /api/mgx/live-report` route and Phase 3 MT5 quote journal.
- Displays only observed symbols, Bid/Ask, spread, source, receive time, freshness and rejected-event counts.
- Trend, chart geometry, news and account risk remain explicitly unassessed/unavailable until their own validated evidence is integrated. The page never derives BUY/SELL from a quote snapshot.
- The room adds no collector, external feed, scheduler, broker adapter, order route or new paid dependency. Execution remains disabled and `NO_TRADE` is the safe default.
