# MGX TITAN — Target Architecture v1

**Document class:** Master target architecture and operating model  
**System identity:** MGX — Molido Global Exchange (internal research, intelligence and governance system)  
**Architecture codename:** TITAN  
**Central intelligence layer:** OMNIBRAIN  
**Status:** Target specification; implementation must be proven phase by phase  
**Operating posture:** Research / simulation / shadow-only; live execution disabled  
**Owner:** Human project owner  
**Coordinator:** ARIAN PRIME  
**Independent oversight:** D12 Risk, Security & Audit; direct reporting to Owner; non-overridable veto

---

## 0. Executive definition

MGX is one coherent financial intelligence and research system. TITAN is its target operating architecture, not a second product or a replacement brand. OMNIBRAIN is the central coordination, deliberation and evidence-synthesis layer inside TITAN.

The architecture is designed to:
1. Discover and identify instruments without fabricating listings or market facts.
2. Ingest only authorized, traceable and time-bounded evidence.
3. Produce independent specialist analysis and preserve disagreement.
4. Challenge claims through adversarial review and quantitative validation.
5. Evaluate execution costs and portfolio-level risk before any human decision.
6. Measure forecast quality and model drift against declared baselines.
7. Preserve an auditable history of inputs, methods, decisions, dissent and corrections.
8. Keep sensitive authority with the human Owner and independent veto with D12.

TITAN does **not** claim to be a regulated exchange, broker, custodian, licensed adviser, deployed autonomous agent fleet, connected market-data terminal or profitable trading system.

## 1. Naming and canonical hierarchy

| Level | Canonical name | Meaning |
|---|---|---|
| System | MGX | The complete product, organization, research and control environment |
| Target architecture | TITAN | The master operating model, boundaries and capability map |
| Central intelligence | OMNIBRAIN | Research routing, deliberation, synthesis, task orchestration and forecast evaluation |
| Governance authority | Owner + D12 | Human approval and independent risk/security/audit veto |
| Organizational units | Divisions and departments | Accountable research and control functions |
| Specialist desks | OMNIBRAIN desks | Cross-disciplinary work-routing blueprints; not extra departments |
| Shared capabilities | Core services | Reusable data, evidence, risk, validation and security services |
| Instrument councils | Asset councils | Seven-function research teams scoped to one canonical instrument |
| Runtime | Local MGX runtime | Local-first application, journal, control center and optional MT5 research adapter |

No parallel "MGX 2", duplicate master brain, competing command hierarchy or second source of truth is permitted. Legacy modules are classified as **reuse**, **refactor**, **quarantine** or **retire** through the migration process in section 17.

## 2. Design principles

1. **Evidence before opinion:** every material claim has provenance, timestamp, scope and limitations.
2. **Abstention is valid:** NO_TRADE and INSUFFICIENT_EVIDENCE are first-class outcomes.
3. **Separation of duties:** proposal, review, veto, approval and execution are distinct permissions.
4. **Fail closed:** missing identity, provenance, permission, risk data or audit integrity blocks sensitive transitions.
5. **Local-first and cost-controlled:** no new hosting, domain, paid API, remote database or provider without explicit Owner approval.
6. **No fabricated state:** unavailable prices, fills, news, volume, broker facts, trader records and performance remain unknown.
7. **Reproducibility:** each research run pins data identity, method version, parameters and code revision.
8. **Point-in-time correctness:** no look-ahead, survivorship leakage, future revisions or hidden sample contamination.
9. **Portfolio context:** an attractive isolated setup is not sufficient if aggregate exposure or liquidity risk is unacceptable.
10. **Independent challenge:** minority views, counter-evidence and dissent remain visible.
11. **Immutable history by design:** corrections append new records; they do not silently rewrite prior decisions.
12. **Human authority:** AI can research and recommend review; it cannot grant itself authority.
13. **Capability honesty:** blueprint, source-implemented, CI-tested, device-tested and production-verified are separate statuses.
14. **Least privilege:** every role, API and future agent receives only the tools and data required for its mandate.
15. **No performance promises:** model confidence and historical returns are not guarantees of future outcomes.

## 3. Seven-layer system architecture

### L1 — Infrastructure and interfaces
- GitHub repository and versioned source of truth.
- Local control center and local persistence.
- Optional local MT5 terminal / Expert Advisor research interface.
- Import/export boundaries for explicitly approved data files.
- No implied cloud hosting or always-on runtime.

### L2 — Runtime and orchestration
- Typed task and workflow contracts.
- Bounded queues, retries, idempotency and dead-letter handling.
- Explicit producer invocation; no claim that a blueprint is an active worker.
- Restart/recovery behavior and operational health reporting.
- Resource limits, timeouts and cancellation.

### L3 — Data, provenance and knowledge
- Canonical asset/instrument registry.
- Source registry, data rights, freshness and provenance.
- Schema validation, quality gates and quarantine.
- Evidence graph, dataset hashes and point-in-time snapshots.
- Research memory and forecast/outcome history.

### L4 — Intelligence and research
- Twelve accountable departments.
- OMNIBRAIN cross-disciplinary desks.
- Asset councils and four-sided debate.
- Quantitative, macro, technical, fundamental, event and execution research.
- Strategy lab and model-risk lifecycle.

### L5 — Decision and portfolio intelligence
- Evidence synthesis and uncertainty reporting.
- Portfolio exposure and correlation.
- Execution-cost model and liquidity analysis.
- Stress testing, scenario analysis and capital preservation.
- Research dispositions only; no order authorization.

### L6 — Governance, security and independent audit
- Identity, authentication and least-privilege authorization.
- Signed, scoped, expiring human approvals for sensitive actions.
- Independent D12 veto and incident/kill-switch controls.
- Append-only audit records and protected backup/checkpoint process.
- Model, data, broker and operational risk controls.

### L7 — Human authority
- Owner defines objectives, constraints and approved scope.
- Owner approves sensitive, public, paid, account-related or irreversible actions.
- Owner receives dissent, risks, unknowns, evidence and status reports.
- Owner approval cannot override an independent D12 veto.

## 4. Organization: four divisions and twelve departments

The canonical organization remains four divisions and twelve departments. OMNIBRAIN desks route work to these departments; they do not create duplicate departments.

### Four divisions
- **V1 — Market & Asset Intelligence**
- **V2 — Quantitative Research & Strategy**
- **V3 — Capital, Broker & Execution Research**
- **V4 — Independent Risk, Security & Audit**

### Twelve departments
| ID | Department | Primary division | Core accountability |
|---|---|---|---|
| D01 | Forex & Market Structure | V1 | FX instruments, price structure, technical research |
| D02 | Quantitative Science & Data Analysis | V2 | Statistics, data science, validation methods |
| D03 | Digital Asset & Protocol Research | V1 | Crypto assets, protocols, token/network identity |
| D04 | Liquidity & Execution Research | V3 | Liquidity, spread, slippage and execution costs |
| D05 | Macro, Rates & Fundamental Research | V1 | Central banks, macro, rates and fundamentals |
| D06 | Equity, Index & Commodity Research | V1 | Listed assets, indices and commodities |
| D07 | World Intelligence & News Verification | V1 | Events, geopolitical context and source verification |
| D08 | Crypto Market Structure & On-chain Research | V1 | Digital-asset market structure and on-chain evidence |
| D09 | Broker & Regulatory Due Diligence | V3 | Entity, licensing, conduct and counterparty risk |
| D10 | Portfolio, Capital & Risk Research | V3 | Aggregate exposure, stress and capital preservation |
| D11 | Strategy Validation & Research Lab | V2 | Backtest, walk-forward, shadow and model lifecycle |
| D12 | Independent Risk, Security & Audit | V4 | Independent review, veto, security and audit |

D12 reports directly to the Owner. It is not subordinate to ARIAN PRIME, any strategy desk, council chair or synthesis judge. No other unit can impersonate D12 or clear its veto.

Each department charter defines: accountable lead role, permitted scope, required inputs, required outputs, prohibited actions, dependencies, service-level expectations, evidence standard, test suite and escalation route. A charter does not prove a staffed or deployed team.

## 5. Six market halls

| ID | Hall | Coverage boundary |
|---|---|---|
| H01 | Forex | FX pairs and broker-specific instrument symbols |
| H02 | Digital Assets | Spot, derivatives and canonical token/network identities |
| H03 | Equities | Listed shares and issuer-level research |
| H04 | Indices | Cash/index benchmarks and derivatives where identified |
| H05 | Commodities | Metals, energy and agricultural commodities |
| H06 | Macro & Rates | Rates, sovereign debt, central-bank and macro series |

Market halls are research-routing boundaries. They are not exchanges, matching engines, venues or proof of market access. Every instrument must identify venue/provider, jurisdiction, contract/specification and timestamp.

## 6. OMNIBRAIN: central intelligence and 24 specialist desks

**Scalable network extension:** `docs/MGX_TITAN_SCALABLE_INTELLIGENCE_AND_FX_DATA.md` defines dynamic currency/instrument councils, 36 reusable role blueprints, 11-seat councils, four-role debate and ten shared councils. These templates expand capacity without pretending that agents are already deployed.

OMNIBRAIN is the single central research coordination layer. It owns intake, routing, workflow state, debate orchestration, synthesis and forecast calibration. It does not own independent risk veto or human approval.

| ID | Desk | Primary department |
|---|---|---|
| C01 | Global Macro Economics | D05 |
| C02 | Central Bank Observatory | D05 |
| C03 | Foreign Exchange Research | D01 |
| C04 | Digital Asset & Protocol Research | D03 |
| C05 | Equities & Corporate Research | D06 |
| C06 | Fixed Income & Sovereign Debt | D05 |
| C07 | Commodities & Precious Metals | D06 |
| C08 | Indices & Cross-Market Benchmarks | D06 |
| C09 | Technical Structure & Price Action | D01 |
| C10 | Liquidity Mapping & Market Structure Concepts | D01 |
| C11 | Quantitative Science & Statistics | D02 |
| C12 | Algorithmic & Systematic Research | D11 |
| C13 | Fundamental Valuation | D05 |
| C14 | News & Event Verification | D07 |
| C15 | Geopolitical & Global Intelligence | D07 |
| C16 | Behavioral Finance & Crowd Dynamics | D02 |
| C17 | Capital Allocation Research | D10 |
| C18 | Portfolio Risk & Stress Science | D10 |
| C19 | Liquidity & Execution Cost | D04 |
| C20 | Broker & Regulatory Due Diligence | D09 |
| C21 | Trader & Strategy Performance Research | D11 |
| C22 | Strategy Arena & Model Validation | D11 |
| C23 | Cybersecurity & Governance | D12 |
| C24 | Strategic Foresight & Scenario Planning | D05 |

Desk IDs and ownership must be unique and validated in code. Supporting departments may collaborate but cannot acquire duplicate primary ownership. Desks are role blueprints and routing definitions, not 24 running autonomous agents.

### OMNIBRAIN operating responsibilities
- Convert an intake request into a typed research plan.
- Resolve canonical asset and scope before analysis.
- Require relevant specialist desks plus Quant, Portfolio Risk and Security coverage where applicable.
- Preserve task state, evidence references, dissent and reviewer disposition.
- Reject outputs from unassigned desks or incomplete runs.
- Synthesize only traceable outputs and expose missing evidence.
- Never translate a research disposition into an order or policy change.

## 7. Eight intelligence engines

These are capability domains implemented through versioned services and models, not necessarily eight independent processes.

1. **Predictive Intelligence:** probabilistic forecasts with declared horizon, target and baseline.
2. **Market Regime Intelligence:** trend, volatility, liquidity and structural regime classification.
3. **Pattern Discovery:** candidate patterns with statistical significance, stability and multiple-testing controls.
4. **Cross-Market Intelligence:** dynamic relationships, lead/lag hypotheses and correlation breakdown.
5. **Strategy Evolution:** controlled strategy experiments, versioning and promotion gates.
6. **Adversarial Intelligence:** falsification, red-team review, data and logic challenge.
7. **Memory & Learning:** retrieval of prior evidence, forecast outcomes and post-mortems without rewriting history.
8. **Decision Quality Intelligence:** calibration, abstention quality, reproducibility, robustness and reviewer disagreement.

A model may be disabled, shadow-only, retired or quarantined. No model self-promotes into live use.

## 8. Ten shared core services

| ID | Service | Required contract |
|---|---|---|
| S01 | Asset & Instrument Registry | Canonical IDs, lifecycle, venue, contract and identity resolution |
| S02 | Data Quality & Provenance | Schema, freshness, gaps, anomalies, source and dataset identity |
| S03 | News, Source & Macro Calendar | Fact/interpretation/forecast/rumor separation and event provenance |
| S04 | Cross-Asset Intelligence | Point-in-time relationships and correlation graph |
| S05 | Quant & Forecast Evaluation | Statistical tests, baselines, calibration and drift |
| S06 | Strategy Validation Lab | Backtest controls, walk-forward, holdout and shadow evaluation |
| S07 | Portfolio Risk & Stress | Aggregate exposure, stress, liquidity and capital limits |
| S08 | Broker Intelligence | Evidence-based due diligence, hard stops and unknown states |
| S09 | Evidence Vault & Decision Ledger | Immutable event history, dossiers, corrections and audit references |
| S10 | Identity, Security & Policy | Authentication, authorization, approval and policy enforcement |

Shared services must be provider-neutral. No service may silently inject a vendor, paid subscription, external API or hosted dependency.

## 9. Councils and structured debate

### Seven-function asset council
1. Chair / research owner.
2. Fundamental, macro or protocol specialist.
3. Technical and market-structure specialist.
4. Quantitative/statistical specialist.
5. News and event verification specialist.
6. Liquidity, venue and execution-risk specialist.
7. Independent critic.

The council's independent critic is not the D12 veto officer. Formal veto and audit identities remain outside the proposing council.

### Four-sided debate
- **Bull:** strongest evidence-based positive thesis.
- **Bear:** strongest evidence-based negative thesis.
- **Adversarial critic:** attempts to falsify both theses and identify data/method failure.
- **Independent judge:** summarizes evidence, uncertainty and disagreement; cannot override D12.

Majority vote is not a substitute for evidence. Preserve minority reports and unresolved disagreements.

### Specialist council variations
- Stablecoins: issuer, reserve, redemption, peg and jurisdiction risks.
- DeFi: protocol, smart-contract, oracle, bridge and governance risks.
- L1/L2: validator, sequencer, decentralization, uptime and ecosystem risks.
- Wrapped/staked assets: custodian, bridge, slashing and redemption risks.
- Meme assets: concentration, manipulation, liquidity and ownership risks.
- Newly listed assets: short history, unlocks, market-maker dependence and data-quality limits.

## 10. Standard research lifecycle

Canonical workflow:

`INTAKE → IDENTITY_RESOLUTION → DATA_INGESTION → QUALITY_GATE → PARALLEL_RESEARCH → ADVERSARIAL_DEBATE → QUANT_VALIDATION → PORTFOLIO_RISK → INDEPENDENT_VETO → HUMAN_REVIEW → SHADOW_OBSERVATION → POST_MORTEM`

### Mandatory dossier envelope
Every research run records:
- run ID, dossier ID, request ID and idempotency key;
- asset/instrument canonical ID, venue, jurisdiction and contract identity;
- timeframe, event horizon and as-of UTC timestamp;
- source IDs, dataset IDs, hashes, revisions and data-rights basis;
- quality state, quarantines, missing fields and known limitations;
- code, model, method and parameter versions;
- claims with claim-level evidence and counter-evidence;
- fact / interpretation / forecast / rumor classification;
- bull / base / bear scenarios, probabilities and invalidation conditions;
- execution-cost assumptions, liquidity and market-impact limits;
- portfolio exposures, correlation and stress flags;
- no-trade conditions, dissent, reviewer and veto disposition;
- append-only audit event references.

### Allowed research dispositions
- `ACCEPT_FOR_HUMAN_REVIEW`
- `REJECT`
- `NO_TRADE`
- `CONFLICTED_NO_TRADE`
- `INSUFFICIENT_EVIDENCE`
- `BLOCKED_BY_RISK_OR_AUDIT`
- `SHADOW_ONLY`

No disposition is a BUY/SELL instruction, account authorization or permission to execute.

## 11. Asset and data governance

### Forex
- Discover symbols from an identified provider/broker; do not assume every broker lists the same symbols.
- Preserve suffixes, contract specifications, trading sessions, swaps, commissions and quote currency.
- Distinguish OTC FX, deliverable products, CFDs and non-convertible/local rates.
- Do not combine official, market, parallel or restricted rates as if they were one fungible market.

### Crypto
- Use dated and reproducible ranking snapshots for any top-N universe.
- Canonical identity includes chain/network and contract address where applicable.
- Detect wrapped, bridged, staked, duplicate ticker, inactive, wash-volume and suspiciously concentrated assets.
- Quarantine ambiguous identities and insufficient-liquidity instruments.
- Never hard-code a supposedly current top-100 list.

### Data quality
- Validate timestamps, timezone, schema, gaps, duplicates, outliers, zero volume and impossible ranges.
- Detect stale, revised, synthetic, delayed and partial data.
- Quarantine failed datasets; never silently fill material missing data.
- Track source independence; multiple URLs from one publisher do not equal independent sources.
- Record data license, terms, privacy, jurisdiction and rate limits before use.

## 12. Quantitative, strategy and forecast governance

Every strategy evaluation must address:
- point-in-time data and survivorship/look-ahead leakage;
- train/validation/test separation and frozen holdout;
- walk-forward and regime-specific stability;
- spread, commission, swap, funding, slippage and market impact;
- latency, liquidity, partial fills and rejected orders where relevant;
- overfitting, multiple testing, parameter search and selection bias;
- benchmark comparison and uncertainty intervals;
- independent replication for material claims;
- shadow period and drift monitoring before any promotion request.

### Forecast ledger
- Record forecast probability, target, horizon, deadline, baseline and source/dataset identity before outcome.
- Lock outcome definitions and record resolution evidence independently.
- Corrections append a new record; do not overwrite the original forecast.
- Use Brier score for probabilistic forecasts and compare with declared baselines.
- Fewer than 30 resolved forecasts is an inadequate sample for a public skill claim; even 30 is not automatic proof of skill.
- Track calibration, discrimination, false positives, false negatives, missed events, abstention quality and drift.

### Strategy lifecycle
`DRAFT → RESEARCH → BACKTESTED → OUT_OF_SAMPLE_VALIDATED → SHADOW → REVIEW_REQUIRED → APPROVED_FOR_LIMITED_PILOT`
  
Promotion to a live execution context is outside this target's automatic authority and requires a separate release program, human authorization, operational safeguards and applicable legal review. Failed strategies move to `RETIRED` with preserved evidence.

## 13. Capital, portfolio and risk framework

Risk is evaluated at instrument, strategy, account and aggregate portfolio levels.

Mandatory dimensions:
- gross/net exposure, leverage and concentration;
- correlated positions and factor/sector/currency exposure;
- drawdown, tail loss, gap risk and stress scenarios;
- liquidity, spread widening, slippage and market impact;
- event, weekend, rollover and venue/counterparty risk;
- funding, financing, borrow and swap assumptions;
- model uncertainty, data quality and operational failure;
- maximum loss budgets and capital preservation constraints.

### Hard stops
- stale, missing or corrupted critical data;
- unknown instrument or venue identity;
- unverified broker/legal entity or material regulatory warning;
- unresolved D12 veto or critical audit finding;
- broken journal integrity or missing protected recovery path;
- missing authorization, expired approval or replayed nonce;
- portfolio limits exceeded or unavailable exposure state;
- abnormal execution-cost assumptions or liquidity collapse.

Risk thresholds are configuration governed by Owner-approved policy, not editable by analysis agents or strategy models. This document does not prescribe personal investment allocations or guarantee risk elimination.

## 14. Broker and venue intelligence

Broker assessments are evidence-based due diligence, not endorsements:
- exact legal entity, regulator, license number and jurisdiction;
- permission scope, restrictions and warning/enforcement history;
- client-money/custody model and insolvency protections;
- withdrawal evidence, complaint patterns and conflict disclosures;
- instrument availability, contract specifications and execution model;
- spread, commission, swaps, financing, slippage and rejection evidence;
- evidence age, source quality and unresolved contradictions.

Hard-stop states include identity/license mismatch, regulator warning or enforcement, and credible withdrawal/custody red flags. Missing evidence remains UNKNOWN or INSUFFICIENT_EVIDENCE, never a positive score by default. Scores cannot override hard stops.

## 15. Security, identity, approvals and independent veto

### Identity
- Trusted server-side identity is required for sensitive actions.
- MFA or equivalent strong authentication is a release gate.
- Session identity, role and organization scope must be validated server-side.
- Caller-supplied actor strings or booleans are not proof of identity.

### Signed scoped approval
An approval record must bind:
- authenticated approver and authority scope;
- exact action, resource and immutable request digest;
- permitted parameters and maximum boundaries;
- issue time, expiry, nonce and one-time consumption state;
- reason, evidence packet and policy version;
- signature/key ID and verification result.

Replay, expiry, scope mismatch, stale digest or missing signature must fail closed. Approval of one action does not authorize another.

### D12 independent veto
- D12 can block a workflow, suspend a model or request an incident response.
- Veto cannot be cleared by ARIAN PRIME, the desk, council, judge or ordinary admin.
- A veto can only be resolved through a documented independent review path with Owner visibility; the original veto and all evidence remain immutable.
- No person or model can both propose and independently approve the same sensitive action.

### Protected audit
- Append-only event history with hash chaining and integrity checks.
- Hash chains are tamper-evident, not sufficient against a privileged filesystem owner.
- Protected off-device backups/checkpoints, key separation and restore drills are required before production claims.
- Secrets are never stored in repository files or logs.

## 16. Runtime, API and control-center contracts

### Runtime
- Explicit producer APIs and typed result envelopes.
- Idempotent task creation and transition IDs.
- Atomic persistence for journal events; domain changes and journal writes are not assumed to be one distributed transaction.
- Retry without recomputing non-idempotent domain operations.
- Bounded pagination, payload sizes, job timeouts and resource quotas.
- Clear degraded/read-only mode when integrity, identity or dependencies fail.

### API policy
- Read endpoints may expose only role-appropriate, sanitized research data.
- Write endpoints require authenticated identity, role, CSRF protection where applicable, schema validation and audit event.
- Sensitive endpoints require signed scoped approvals and independent policy checks.
- No endpoint accepts a bare `approved=true` or caller-asserted actor as authority.
- Every endpoint has authorization, negative, replay, concurrency and audit tests.

### Control center
- Show actual system state, not decorative green indicators.
- Distinguish configured, source-implemented, CI-built, CI-tested, device-tested and production-verified.
- Surface data freshness, journal integrity, identity readiness, backup age, veto state and live-execution disabled state.
- Show source references, unknowns, warnings, dissent and task blockers.
- Keep research dashboards read-only unless a guarded workflow is explicitly implemented.

## 17. Legacy rationalization and migration rules

No blanket deletion of legacy code. Every module is classified:

| Classification | Rule |
|---|---|
| REUSE | Compatible, tested, no duplicate ownership; retain with explicit owner |
| REFACTOR | Valuable behavior but contract, naming, security or dependency mismatch |
| QUARANTINE | Unclear provenance, unsafe execution path, untested or conflicting behavior; isolate and disable |
| RETIRE | Redundant, dead, insecure or superseded; remove only after dependency and history review |

### Migration sequence
1. Freeze a source snapshot and record branch/commit/backup references.
2. Inventory all modules, workflows, APIs, permissions, data stores and entry points.
3. Build dependency map and detect duplicate names, registries, brains, dashboards and execution paths.
4. Map every retained capability to one canonical TITAN owner and contract.
5. Add compatibility adapters where migration is safer than immediate replacement.
6. Add tests proving no duplicate ownership, permission escalation or data loss.
7. Move call sites in small, reviewable changes.
8. Quarantine unused modules and observe CI before removal.
9. Remove only after reference scan, tests and documented rollback.
10. Preserve Git history and archive branches; do not erase audit history.

No automatic merge, rebase, branch deletion or destructive cleanup is part of this target specification.

## 18. Operational status model

Use only these evidence-based labels:
- **NOT_IMPLEMENTED**
- **ARCHITECTURE_DEFINED**
- **SOURCE_IMPLEMENTED**
- **CI_BUILT**
- **CI_TESTED**
- **LOCAL_RUNTIME_TESTED**
- **MT5_DEVICE_TESTED**
- **DEMO_ENVIRONMENT_TESTED**
- **PRODUCTION_VERIFIED**
- **BLOCKED**
- **RETIRED**

A status requires evidence attached to an exact commit and environment. CI passing does not prove MT5 compilation, broker connectivity, market-data correctness, demo behavior, production safety or profitability.

## 19. Incident, resilience and recovery

Incident classes include corrupted data, source compromise, credential compromise, journal integrity failure, identity outage, unexpected execution attempt, runaway job/cost, broker anomaly and model drift.

Required response:
1. Fail closed and disable affected write paths.
2. Preserve logs, hashes and relevant evidence.
3. Notify Owner and D12 with scope and known unknowns.
4. Revoke compromised credentials/tokens and invalidate sessions where applicable.
5. Restore only from a verified backup to a new target; never overwrite the sole known-good copy.
6. Reconcile journal and domain state before resuming.
7. Run a documented post-mortem and regression tests.
8. Require explicit human release approval after independent review.

## 20. Testing and acceptance gates

### Architecture tests
- Exact counts and unique IDs for divisions, departments, halls, desks and services.
- One primary owner per department; no duplicate desk ownership.
- D12 independence and non-overridable veto.
- No role, desk, model or council has live order permission.

### Data and research tests
- Canonical identity collisions and ambiguous tickers.
- Stale, malformed, missing, revised and out-of-order data.
- Provenance, license and source-independence validation.
- Look-ahead, leakage, survivorship and multiple-testing controls.
- Forecast locking, independent resolution and idempotency.

### Security tests
- Unauthorized role, tenant/scope and object access.
- Missing/expired/forged/replayed approval.
- Veto bypass attempts and privilege escalation.
- CSRF, input bounds, secrets exposure and audit tampering.
- Concurrent nonce consumption and duplicate task/output submission.

### Runtime tests
- Restart, crash, disk-full and journal outage.
- Retry without recomputing producer results.
- Backup integrity, restore to new path and recovery drills.
- Concurrent writers, WAL behavior, bounded pagination and degraded mode.

### Release acceptance
A phase is complete only when:
1. Scope and acceptance criteria are documented.
2. Source changes are committed to a dedicated branch.
3. Exact-head CI is green.
4. Security and negative tests pass.
5. Evidence and limitations are documented.
6. No unresolved critical/high finding remains without explicit risk acceptance.
7. Owner reviews sensitive scope before promotion.
8. No PR is merged merely because the implementation exists.

## 21. Delivery roadmap

| Phase | Deliverable | Exit evidence |
|---|---|---|
| T0 | Architecture baseline and inventory | Signed-off target charter, dependency map |
| T1 | Canonical organization and registry | Structural tests and unique ownership |
| T2 | OMNIBRAIN integration | Desk routing, evidence envelope, workflow tests |
| T3 | Data/provenance and knowledge | Quality, rights, snapshot and evidence-graph tests |
| T4 | Quant, forecast and strategy lab | Frozen holdout, walk-forward and calibration tests |
| T5 | Portfolio risk and broker intelligence | Aggregate exposure, hard-stop and stress tests |
| T6 | Identity, approvals and D12 enforcement | MFA, signed approvals, replay and veto tests |
| T7 | Protected audit and recovery | Off-device checkpoint, restore drill, key separation |
| T8 | Control-center operationalization | Truthful status dashboard and authorization tests |
| T9 | MT5 research adapter | MetaEditor compile, Strategy Tester and source-to-device parity |
| T10 | Shadow pilot | Time-bounded evidence, independent audit and stop criteria |
| T11 | Separate production-readiness review | Legal, security, operations and explicit Owner authorization |

T0–T8 can be developed with a GitHub-centered workflow, but GitHub Actions is not a continuously running production host. T9 requires an actual compatible MT5 environment. T10/T11 require separately approved infrastructure, provider rights, legal review and operational controls. None is implied by this document.

## 22. Current implementation boundary and known gaps

The repository already contains foundations for:
- four-division organization, twelve departments, six halls and ten shared services;
- OMNIBRAIN's 24 desk blueprints, asset council, debate, workflow and forecast evaluation;
- local Phase 3 SQLite WAL journal, typed bridge, producer façade and verified local backup;
- broker due-diligence rubric, research/market-structure services and fail-closed authority contracts;
- local control-center endpoints and CI tests.

These foundations are not equivalent to a complete TITAN deployment. Known release gaps include:
- PR14/PR15 integration and main-branch divergence review;
- complete application-wide producer routing;
- authenticated trusted identity and MFA;
- signed scoped approvals, atomic nonce/replay protection and independent veto enforcement;
- protected off-device backups and independent checkpoint anchoring;
- data provider rights and real, validated market feeds;
- full concurrency/restart/recovery and authorization-boundary testing;
- MetaEditor compilation, MT5 Strategy Tester and actual device/demo evidence;
- legal review for any external financial service or execution activity.

## 23. Non-goals and explicit prohibitions

- No fake or simulated data represented as live facts.
- No fabricated trader identities, track records, fills, prices or performance.
- No automatic live orders, withdrawals, custody, account changes or risk-limit changes.
- No automatic public publishing, paid subscription or irreversible action.
- No new VPS, domain, hosting, remote database or external provider without explicit Owner approval.
- No claim that role blueprints are staffed or autonomous agents are running.
- No claim that GitHub Actions is a production runtime.
- No claim of regulatory status, investment advisory authorization or profitability.
- No deletion of useful history or legacy modules before dependency review and backup.

## 24. Definition of done for the TITAN target

The target architecture is considered structurally accepted when:
- MGX is the sole system identity; TITAN is the only master target architecture; OMNIBRAIN is the sole central intelligence coordinator.
- Canonical organization, ownership and routing are machine-validated.
- All material research is evidence-bound and reproducible.
- Portfolio risk, adversarial challenge and D12 independent veto are mandatory gates.
- Sensitive actions require trusted identity and signed scoped human approval.
- Audit and recovery controls have passed independent restore and tamper tests.
- Status reporting accurately distinguishes design, code, CI, device and production evidence.
- Legacy components are mapped to REUSE / REFACTOR / QUARANTINE / RETIRE with tested migration.
- Live execution remains disabled until a separate, explicit, reviewed release program authorizes a tightly bounded pilot.

## 25. Implementation reconciliation record (2026-12-11)

The implementation boundary audit and unresolved department identity conflict are recorded in [MGX Architecture Decision Record — Canonical Boundaries and Reconciliation](MGX_ARCHITECTURE_DECISION_RECORD_2026-12-11.md).

Important: the D01–D12 naming and ownership discrepancy between this target document and the current executable registry is a migration blocker. Do not silently reinterpret packet department IDs, change routing ownership, or create aliases until the Owner approves a canonical mapping. The decision record is authoritative for the conflict status and current fail-closed handling; it does not supersede this target architecture.

**Final architectural rule:** MGX is the system. TITAN is its architecture. OMNIBRAIN is its central intelligence. D12 is independent oversight. The Owner retains final human authority. Evidence, safety and reproducibility outrank speed, complexity and agent count.
