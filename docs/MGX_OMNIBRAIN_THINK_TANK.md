# MGX OMNIBRAIN — Global Think Tank & Cross-Disciplinary Command Layer

**Status:** architecture and deterministic review contracts implemented on a feature branch. This is not a deployed agent fleet, staffed organization, market-data service, broker, exchange, licensed adviser or live-trading system.

## 1. Purpose

OMNIBRAIN is the cross-disciplinary deliberation and synthesis layer for the existing MGX organization. It coordinates all existing specialist blueprints without creating duplicate departments or pretending that role definitions are running agents.

It is additive to the canonical organization:
- 4 divisions remain unchanged.
- 12 departments and their single primary owners remain unchanged.
- 6 market halls remain unchanged.
- 10 shared services remain unchanged.
- 7 asset-council functions remain unchanged.
- Existing 16 thought roles, 16 financial-adviser research roles and 16 trusted-assistant blueprints are reused; no artificial agent-count inflation.
- 24 cross-disciplinary command desks are added as routing/coverage blueprints, not new departments.

## 2. Twenty-four command desks

The desk registry is in `mgx/omnibrain.py`. Each desk has a unique ID, mandate, one primary department owner, supporting departments, required evidence, deliverables and hard stops.

| ID | Desk | Primary owner |
|---|---|---|
| C01 | Global Macro Economics | D05 |
| C02 | Central Bank Observatory | D05 |
| C03 | Foreign Exchange Research | D01 |
| C04 | Digital Asset & Protocol Research | D08 |
| C05 | Equities & Corporate Research | D05 |
| C06 | Fixed Income & Sovereign Debt | D05 |
| C07 | Commodities & Precious Metals | D05 |
| C08 | Indices & Cross-Market Benchmarks | D01 |
| C09 | Technical Structure & Price Action | D01 |
| C10 | Liquidity Mapping & Smart-Money Concepts | D01 |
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

Supporting departments are explicitly declared in code. They are collaborators, not duplicate owners. Forex, crypto, equities, indices, commodities and macro/rates remain routed through the existing six market halls.

## 3. Deliberation councils

### Asset council — seven functions
1. Chair / research owner
2. Fundamental or protocol specialist
3. Technical structure
4. Quantitative research
5. News and event verification
6. Liquidity and execution
7. Independent critic

The reviewer and risk-veto officer must be separate from council members.

### Four-sided debate
- Bull: strongest evidence-based positive thesis.
- Bear: strongest evidence-based negative thesis.
- Adversarial critic: attempts to falsify both theses and find data/method failure.
- Independent judge: summarizes the evidence and disagreement; cannot override D12.

The four seats are analytical perspectives, not votes that can replace evidence. A valid outcome can be no-trade, conflicted, blocked or insufficient evidence.

## 4. Twelve-stage research workflow

`INTAKE → IDENTITY_RESOLUTION → DATA_INGESTION → QUALITY_GATE → PARALLEL_RESEARCH → ADVERSARIAL_DEBATE → QUANT_VALIDATION → PORTFOLIO_RISK → INDEPENDENT_VETO → HUMAN_REVIEW → SHADOW_OBSERVATION → POST_MORTEM`

Every research run should preserve:
- unique run and dossier IDs;
- canonical instrument, venue, jurisdiction and timeframe;
- UTC as-of time, source IDs, dataset hashes and revision state;
- quality/quarantine result and license/usage basis;
- method, parameter and model versions;
- claims, evidence, counter-evidence and assumptions;
- bull/base/bear scenarios and invalidation conditions;
- costs, liquidity, exposure, stress and no-trade flags;
- reviewer identities, dissent, veto and audit references.

## 5. Fail-closed decision contract

The deterministic `evaluate_review(...)` gate is not a trading model:
- An independent risk veto or unresolved critical audit finding always returns `BLOCKED_BY_RISK_OR_AUDIT`.
- Missing provenance, evidence, dataset hash, UTC timestamp, quality clearance, independent review, required out-of-sample validation or complete cost model returns `INSUFFICIENT_EVIDENCE`.
- Unresolved material disagreement returns `CONFLICTED_NO_TRADE`.
- Only a fully documented and reviewed research packet returns `READY_FOR_HUMAN_REVIEW`.

Even the last state is not a trade approval, BUY/SELL instruction, risk-limit change or live execution permission. Owner approval is still required for sensitive actions. D12's independent veto is unoverridable by ARIAN PRIME, councils, desks or synthesis judge.

## 6. Performance and quality measurement

New controls:
- Forecast ledger with timestamped probabilities, outcome definitions and immutable resolution records.
- Brier score for binary forecast calibration, compared with a declared baseline.
- Minimum 30 resolved forecasts before publishing a calibration summary; smaller samples are explicitly flagged as inadequate, not promoted as skill.
- Separate quality measures for data freshness, source reliability, reproducibility, calibration, out-of-sample robustness, risk completeness and reviewer disagreement.
- Track false positives, false negatives, missed events, abstention quality and forecast drift; do not rank analysts by raw P&L alone.
- Blind review and preregistered hypotheses reduce hindsight and confirmation bias.
- Every model/desk must retain version, dataset hash, method, cost assumptions and independent challenge.

The Brier helper validates input and computes a metric only. It does not claim that a forecast is profitable or statistically skilled.

## 7. Additional strategic recommendations

1. **Forecast registry:** timestamp forecasts before outcomes; lock outcome definitions and record corrections.
2. **Claim-level evidence graph:** link each material statement to source, timestamp, dataset and reviewer; distinguish fact, interpretation, forecast and rumor.
3. **Source reliability and freshness:** score source quality by domain and evidence type; stale or secondary-only claims are downgraded.
4. **Data-rights gate:** record source license, API terms, rate limits, privacy and jurisdiction before ingestion; no scraping or paid API without approval.
5. **Pre-mortem and red-team:** require failure scenarios, disconfirming evidence and explicit invalidation before human review.
6. **Model-risk registry:** version model purpose, intended use, limits, owner, validation state, drift and retirement triggers.
7. **Conflict-of-interest register:** disclose commercial relationships, broker incentives, affiliate payments and analyst exposure where relevant.
8. **Cost and compute budgets:** local-first defaults, bounded jobs, quotas and no new paid service without owner approval.
9. **Dissent preservation:** never average away conflicting analyses; retain minority reports and why they disagree.
10. **Incident and kill-switch playbook:** suspend research pipelines on corrupted data, compromised credentials, audit-chain failure or policy bypass; keep execution disabled.
11. **Independent replication:** critical findings need a second independent method or source where feasible.
12. **Post-mortem loop:** compare forecasts with outcomes, tag error types, update methods only under version control and preserve the prior baseline.

## 8. Security, authority and operating limits

- Owner is final human authority for sensitive, paid, public, irreversible and account-related actions.
- ARIAN PRIME routes and consolidates only; it cannot change risk policy, rewrite specialist findings or override veto.
- D12 reports directly to Owner and remains independent from proposer, analyst, council chair and synthesis judge.
- No AI role has broker credentials, custody, withdrawal, risk-limit change, external publication or live-order permission.
- No fabricated prices, volumes, news, fills, trader records, broker status or performance.
- No external market/news provider, paid API, hosted service, VPS, domain or remote database is introduced by this architecture.
- Role blueprints are not deployed agents. Each future runtime identity requires authenticated identity, least-privilege tools, independent tests, cost approval, monitoring and human escalation.
- The system remains research/simulation/shadow-only. No production or profitability claim is made.

## 9. Implementation and verification

Files:
- `mgx/omnibrain.py`: 24 desk registry, council/debate contracts, 12-stage workflow, fail-closed assessment and forecast calibration helpers.
- `mgx/tests/test_omnibrain.py`: registry integrity, no duplicate departments, review gate ordering, veto behavior, cost/out-of-sample requirements and calibration tests.
- `docs/MGX_OMNIBRAIN_THINK_TANK.md`: this operating charter.

Run:
```bash
python -m unittest mgx.tests.test_omnibrain -v
python -m unittest mgx.tests.test_organization -v
python -m unittest discover -s mgx/tests -v
```

GitHub Actions is authoritative CI evidence for the exact branch head. Passing unit tests do not establish agent deployment, external data connectivity, MetaEditor compilation, MT5 Strategy Tester results, demo-account behavior or profitability.

## 10. Release gates / next work

- Connect control-center views to read-only registry and research dossier APIs.
- Route existing department outputs into a typed OMNIBRAIN evidence envelope and Phase 3 journal; do not duplicate or silently transform evidence.
- Add authenticated identity, MFA, signed scoped approvals, nonce/replay protection and independent veto enforcement before sensitive workflows.
- Add external protected backups and independent checkpoint anchoring.
- Run concurrency, restart, recovery and authorization-boundary tests.
- Keep PR draft until exact-head CI, code review and owner acceptance. Do not merge automatically.


Task lifecycle added to the coordinator: every routed desk starts as PENDING; authenticated operators may move it to IN_PROGRESS or BLOCKED, then back from BLOCKED to IN_PROGRESS. COMPLETED requires a persisted evidence-backed desk output. Invalid transitions and attempts to reopen completed work are rejected. Each transition is append-only, idempotent by transition ID and reflected in dashboard task counts. This is a human-operated research work queue; it does not claim that autonomous desk agents are running.


## 11. Operational coordinator and control-center integration

The operational layer is in `mgx/omnibrain_runtime.py`:
- `EvidenceEnvelope` rejects missing/invalid provenance, non-UTC timestamps, unsupported asset classes, invalid dataset hashes, missing license basis and incomplete fact/interpretation separation.
- `OmniBrainCoordinator.plan_research` routes by asset class or explicit desk IDs, and always adds quantitative, portfolio-risk and security coverage (C11/C18/C23). Plans are idempotently persisted in the Phase 3 hash-chain journal.
- Desk outputs are accepted only with evidence IDs and explicit limitations.
- Forecasts are timestamped before outcomes; resolution is a separate append-only event with source references. Duplicate resolution is rejected.
- Brier score and baseline Brier are computed from resolved records. Samples below 30 are flagged as insufficient for a calibration claim.
- `review_run` applies fail-closed review rules and cannot authorize an order.

Control-center APIs:
- `GET /api/mgx/omnibrain/registry`
- `GET /api/mgx/omnibrain/dashboard`
- `POST /api/mgx/omnibrain/plan`
- `POST /api/mgx/omnibrain/outputs`
- `POST /api/mgx/omnibrain/forecasts`
- `POST /api/mgx/omnibrain/forecasts/{forecast_id}/resolve`

The dashboard reads the registry and journal counts. Write endpoints require an authenticated analyst/trader/admin session; viewer access is read-only. The session actor reference is attribution only, not a separately verified enterprise identity. The system does not autonomously create desk analyses or run LLM agents. A routed plan is a persisted work plan, not completed research.

Additional test commands:
`python -m unittest mgx.tests.test_omnibrain_runtime -v`
`cd apps/control_center && PYTHONPATH=. python -m pytest -q tests`
