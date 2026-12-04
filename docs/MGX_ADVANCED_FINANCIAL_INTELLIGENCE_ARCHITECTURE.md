# MGX — Advanced Financial Intelligence Architecture
**Status:** canonical integration blueprint + fail-closed research contract (v1)
**Scope:** the 16 requested intelligence engines across all registered MGX asset classes.
**Release class:** research / governance integration only; not production trading authorization.

## Executive architecture decision
MGX shall have one canonical financial-intelligence pipeline and one registry of 16 engine contracts. The 16 names are capability domains, not 16 duplicate runtimes or claims of 16 staffed AI systems. Existing modules remain the system of record for their domain. New development fills documented gaps and adds adapters; it must not create parallel ledgers, risk guards, asset registries, broker scorers, strategy runners or data-quality gateways.

## Canonical 16-engine registry
| ID | Engine | Canonical owner | Existing implementation reused | Current status |
|---|---|---|---|---|
| FIC | Financial Intelligence Core | OMNIBRAIN | omnibrain runtime, Phase 3 journal | Partial composition |
| RISK | Advanced Risk Management | Portfolio Risk | Phase 2 exposure, portfolio/risk behavior guards, risk state store | Partial |
| PROP | Prop Firm Intelligence | Prop Compliance | FTMO compliance, behavior guard | Partial; general rule packs missing |
| SUPREME | Supreme Financial Council | OMNIBRAIN | OMNIBRAIN; PR #16 pre-trade council candidate | Partial; PR #16 remains separate Draft |
| REGIME | Market Regime Detection | Quant Research | analysis units, analytics | Partial; calibrated regime model missing |
| OPPORTUNITY | Global Opportunity Scanner | World Intelligence | MIEDS deterministic scanner, asset registry, market halls, OMNIBRAIN routing | Partial; candidate ranking and hard stops exist, but universe scheduling, live source orchestration and validated scores are missing |
| SELECTOR | Adaptive Strategy Selector | Strategy Validation | execution lab, model-risk lifecycle, ensemble modules | Not implemented as governed selector |
| MONTECARLO | Monte Carlo & Scenario Lab | Scenario War Room | deterministic Phase 2 scenario engine | Partial; stochastic Monte Carlo missing |
| BROKER | Broker Intelligence | Broker Intelligence | mgx/brokers.py, execution lab, broker directory | Partial; supplied-evidence only |
| PORTFOLIO | Portfolio Intelligence | Portfolio Risk | Phase 2 exposure, portfolio guard, risk state | Partial |
| DATA | Financial Data Integrity | Data Quality | registry, ingest, quality modules, ledger, journal | Partial |
| STRATEGY | Strategy Research & Validation | Strategy Validation | execution lab, model risk, ensemble analytics | Partial; real OOS evidence missing |
| LEARNING | Adaptive Learning Lab | Model Validation | memory graph, performance memory, cognitive cells | Partial; governed model learning missing |
| CRISIS | Crisis Command Center | Operational Resilience | crisis lab, backup, journal | Partial; operational incident orchestration missing |
| INDEPENDENT | Independent Risk & Compliance Gate | D12 | governance control plane, authority, decision registry | Policy-only; trusted identity integration missing |
| ADVERSARIAL | Adversarial Decision Council | OMNIBRAIN | four-perspective debate, think tank; PR #16 candidate | Partial |

The executable registry lives in `mgx/financial_intelligence_architecture.py`. Each entry declares ownership, reused modules, required inputs, outputs, hard stops and anti-duplication policy.

## Canonical decision pipeline
```text
Asset & Instrument Registry
  -> Source Rights / Provenance / Data Integrity
  -> Market Data Quality & Point-in-Time Snapshot
  -> Market Regime Detection
  -> Global Opportunity Scanner
  -> Geometry / Fundamental / News / Quant Research
  -> Adversarial Debate + Supreme Financial Council
  -> Strategy Research & Validation
  -> Adaptive Strategy Selector (validated versions only)
  -> Portfolio Intelligence + Monte Carlo / Stress Lab
  -> Prop Firm Rule Gate (when applicable)
  -> Independent D12 Risk & Compliance Veto
  -> Human Owner Review
  -> Shadow / Demo validation (separately gated)
```

A downstream positive result cannot clear an upstream failure. The order of gates is a safety precedence, not an instruction to trade. No research engine calls an order API.

## Standard research contract
Every engine input/output is associated with:
- `run_id`, `packet_id`, schema version, engine ID/version and deterministic config hash;
- canonical asset/instrument ID, venue/provider, account jurisdiction if relevant, timeframe;
- UTC `as_of`, received timestamp, candle-finality and data-latency status;
- source/evidence IDs, source rights basis, dataset hash and quality verdict;
- explicit facts, interpretations, forecasts, assumptions and counter-evidence;
- uncertainty, coverage, limitations, abstentions and invalidation conditions;
- strategy/model version, parameter hash, costs and execution assumptions;
- risk/prop review IDs, independent reviewer identity, veto state and human disposition.

Unknown, stale, unlicensed, incomplete or future-dated data is not imputed into a PASS. Synthetic fixtures must be labeled synthetic and cannot enter a live-fact channel.

## Authority and veto order
1. Data integrity can quarantine a dataset/instrument.
2. Prop Firm Intelligence can block an account-specific candidate when rules are violated or unknown.
3. Portfolio Risk can veto for exposure, drawdown, liquidity, concentration, stress or cost.
4. D12 Independent Risk & Compliance can independently veto/suspend; no coordinator, strategy, council, owner delegate or AI can override its veto.
5. The Owner alone can approve sensitive actions after all required reviews. Approval does not waive legal, prop or platform constraints.
6. Execution remains disabled in this architecture contract. `READY_FOR_HUMAN_REVIEW` is not a trade authorization.

## Prop-firm rule model
Rule packs must be versioned by firm, program, account type, jurisdiction and effective date. Model separately: daily loss calculation (equity/balance and reset timezone), max loss/static/trailing drawdown, profit target, consistency rules, minimum trading days, restricted news/overnight/weekend holding, prohibited strategies, lot/leverage limits, payout and inactivity rules. Each rule requires source citation, checked timestamp, effective date and interpretation confidence. Unknown or stale critical rule => BLOCK. Do not hard-code a generic FTMO profile as all firms' rules.

## Adaptive selector and learning safeguards
Selector candidates are immutable strategy versions with explicit intended regime, instrument universe, timeframes, cost assumptions, validation dataset hashes, walk-forward/OOS report, sample adequacy, drawdown and prop compliance. Selector may abstain. It may not optimize on the live holdout or auto-promote a candidate.

Learning is a proposal pipeline: observe -> label outcome -> diagnose error -> create candidate version -> train/research -> frozen holdout -> walk-forward -> independent model-risk review -> shadow evaluation -> human approval. Rollback to prior version is mandatory. Experience memory is not itself model training or evidence of improved performance.

## Monte Carlo and scenario lab
The existing deterministic shock engine remains the scenario source of record. A Monte Carlo extension must declare return distribution/model, dependence/correlation assumptions, regime conditioning, costs, seed, sample count, tail quantiles and uncertainty. Stress scenarios and Monte Carlo outputs are assumptions/simulations, not market forecasts or guarantees. Backtest and simulation results must not be conflated with realized performance.

## Crisis command
Incident classes include corrupted market data, journal-chain failure, risk/prop breach, stale feed, broker/counterparty event, model drift, compromised identity and recovery failure. Each incident requires severity, scope, evidence preservation, containment owner, independent reviewer, verified backup, recovery test and post-incident review. A local backup/hash chain is not tamper-proof against privileged filesystem replacement.

## Existing-module rationalization
- Keep `mgx/brokers.py` as broker evidence scoring; `modules/broker_directory` remains directory/discovery, not a second scoring engine.
- Keep `mgx/registry.py` and Phase 2 asset lifecycle as identity/lifecycle authorities; adapters must reconcile IDs rather than duplicate registries.
- Keep `mgx/data_quality.py`, `mgx/market_data_ingest.py`, and `modules/market_data_quality` only with explicit layer boundaries: ingestion validation, domain quality checks, shared schema adapter. Do not run competing verdicts without precedence.
- Keep `mgx/phase2_services.py` for deterministic exposure, scenario, execution cost, model risk and research services.
- Keep `modules/portfolio_risk_guard`, `modules/risk_behavior_guard`, and `modules/risk_state_store` as distinct scoped controls until dependency and test review proves safe consolidation.
- Keep `mgx/omnibrain.py` / runtime as deliberation/routing; no duplicate council registry.
- Keep `mgx/chart_geometry.py` as geometry research; it is an evidence producer, not strategy or risk gate.
- No legacy module is deleted in this phase. A deletion requires import/call-site search, test coverage, migration plan and backup.

## Mandatory validation and release gates
1. Unit and contract tests for all 16 engine interfaces.
2. Integration tests for canonical packet, schema compatibility and idempotent journaling.
3. No-look-ahead, timestamp, incomplete-candle and replay tests.
4. Walk-forward, frozen holdout and OOS tests with multiple-testing/leakage controls.
5. Costs include spread, commission, swap/funding, slippage and market impact where applicable.
6. Prop rule packs are tested across reset timezone, static/trailing loss and event windows.
7. Risk stress tests include correlated positions, gaps, spread widening, liquidity collapse and concurrent exposure updates.
8. Veto precedence, identity separation, replay resistance and API/worker/terminal bypass tests.
9. Adaptive learning rollback and no-auto-promotion tests.
10. Crisis backup/restore and tamper-evidence recovery tests.
11. Performance/coverage and failure-injection tests.
12. Independent review, documented limitations and owner acceptance before any promotion.

## Current limitations (explicit)
No live market feed, broker/account connection, authenticated owner approval service, trusted identity provider, full 16-engine runtime, complete Monte Carlo, universal prop-firm rules database, production opportunity scanner, governed adaptive model training, operational crisis orchestration or live order execution is added by this architecture baseline. PR #16 is an independent Draft candidate and must be reviewed/integrated separately. CI tests prove code contracts only, not profitability, live data availability or production readiness.

## MIEDS integration boundary

MIEDS (`mgx/mieds.py`) is the canonical market-intelligence and entry-discovery consumer layer. It consumes validated market observations, existing market-structure and chart-geometry findings, regime/fundamental/volume evidence when available, and existing broker/risk/prop reviews. It does not duplicate any of those engines. See [MIEDS specification](MGX_MIEDS_MARKET_INTELLIGENCE_ENTRY_DISCOVERY.md).

MIEDS opportunity scoring is a transparent unvalidated baseline until walk-forward and frozen out-of-sample calibration. Its current final-decision helper never emits BUY/SELL instructions; it returns research dispositions only. Price levels and cost inputs must be supplied from validated evidence, never generated to fill missing data. Supreme Entry Council seats are blueprints, not active autonomous agents.


## Account survival hard-gate integration

MGX Real & Prop Account Survival Intelligence is a separate cross-cutting control plane, not an additional item in the 16-engine research registry. MIEDS and all strategy engines are proposal sources only. Account-level daily/max drawdown, margin, exposure, account-specific risk policy, prop rules and emergency lock are evaluated independently before a human review can be requested. Details and current release limits are specified in [MGX Real & Prop Account Survival Intelligence](MGX_REAL_PROP_ACCOUNT_SURVIVAL_INTELLIGENCE.md).

The offline implementation is in mgx/account_survival.py and persists account twin snapshots to the existing Phase 3 journal. It does not add a broker connection or order path. An account decision marked APPROVED is still human-review-only and never authorizes execution.


## GFIMAC evidence layer

The 16-engine financial architecture consumes standardized evidence from [GFIMAC](MGX_GLOBAL_FINANCIAL_INTELLIGENCE_MARKET_AWARENESS_CENTER.md). GFIMAC supplies source contracts, event/receive/process timestamps, category-specific freshness, quality states, market-scope-aware conflict detection and deterministic evidence hashes. It is not a seventeenth financial engine and does not replace existing owners. Financial research must reject stale, invalid, conflicted or unverified inputs; Account Survival remains the independent account-level hard gate.
