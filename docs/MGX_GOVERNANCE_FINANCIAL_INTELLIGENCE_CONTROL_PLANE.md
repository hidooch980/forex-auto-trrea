# MGX Governance & Financial Intelligence Control Plane — Phase 1

## Status and scope

This is a machine-readable governance blueprint with deterministic policy tests. It does **not** create staffed offices, autonomous agents, a licensed exchange, a data feed, an identity provider, an approval service, or live execution. All 14 capability lines are structural service contracts only.

## Fourteen integrated capability lines

| ID | Capability | Accountable domain | Primary output |
|---|---|---|---|
| G01 | Global Risk Intelligence | Portfolio Risk | Aggregated exposure, alerts, stress reports |
| G02 | World Financial Intelligence | World Intelligence | Sourced event briefs and macro impact maps |
| G03 | Financial Forensics | Independent Risk & Audit | Evidence-backed anomaly cases |
| G04 | Liquidity Intelligence | Liquidity & Execution | Liquidity profiles and execution-cost reports |
| G05 | Asset Lifecycle | Asset Registry | Instrument lifecycle and quarantine records |
| G06 | Research Library | Evidence Ledger | Versioned research and reproducibility manifests |
| G07 | Scenario War Room | Strategy Validation | Scenario matrices and recovery playbooks |
| G08 | Strategy Competition | Quant Research | Cost-aware comparisons and holdout reports |
| G09 | Executive Intelligence | ARIAN PRIME coordination | Management briefs and blocked-work register |
| G10 | Recovery Command | Operational Resilience | Restore evidence and incident reviews |
| G11 | Model Risk Office | Model Validation | Independent model opinions and drift reports |
| G12 | Data Provenance Office | Data Quality | Source lineage and entitlement status |
| G13 | Counterparty Intelligence | Broker Intelligence | Counterparty dossiers and concentration maps |
| G14 | Portfolio Command | Portfolio Risk | Portfolio risk snapshots and capital scenarios |

Each capability maps to existing C01–C20 cross-cutting control domains. An explicit ownership bridge maps all 14 capability owners to the canonical D01–D12 departments, S01–S10 shared services or the ARIAN_PRIME command role. D12 is reserved exclusively for independent oversight. Automated integration validation rejects unknown owners and control IDs. The registry avoids creating a second market-hall router or duplicating the seven-institution and twelve-hall taxonomy.

## Command and independence

- Owner: final human authority for sensitive decisions.
- ARIAN PRIME: central coordinator; may route work and consolidate reporting, but cannot approve sensitive actions or veto.
- Division and department leads: accountable for scoped research delivery.
- Researchers and AI assistants: may collect evidence and propose research; cannot review themselves, approve sensitive actions, change risk limits, or execute.
- Independent Risk & Audit: direct reporting to Owner; can veto or suspend within its defined scope. No coordinator, division, AI assistant or trading unit can override the veto.
- Independent reviewer and auditor: review evidence and controls, not their own proposals.
- Operator: performs only separately authorized operational steps; no implied trading permission.

## Separation of duties

Every sensitive workflow records distinct proposer, reviewer, approver and executor identities plus a separate risk-veto identity. These are identity IDs, not user-supplied role labels. The registry rejects actor collisions. The approver remains the human Owner; the executor is not the approver. Risk & Audit is outside that chain.

## Fail-closed policy

The governance control-plane enforces:
- live orders, fund movement, account connection, paid-service activation, public publishing, risk-limit changes and sensitive approvals are denied for every role until a trusted, scoped, authenticated approval adapter exists;
- AI assistants can propose research but cannot review, veto, approve or execute;
- ARIAN PRIME can coordinate but cannot veto;
- only the Risk & Audit role has the independent veto capability;
- workflow status can reach READY_FOR_HUMAN_REVIEW only. It never means approved or executable;
- veto takes precedence over positive evidence or review gates;
- missing evidence, failed data quality, unresolved material conflict or missing independent review blocks progression.

This is still a policy primitive. It is not system-wide enforcement until integrated into every API, worker, dashboard, export, terminal and execution boundary with authenticated principal mapping and bypass tests. Approval remains unavailable, not merely hidden.

## Data, model and research controls

1. Every research result carries asset/instrument identity, venue, timeframe, source IDs, dataset ID, as-of UTC, data-quality status, algorithm version and run ID.
2. News is separated into verified fact, interpretation, forecast and unconfirmed report.
3. Data rights and permitted purpose are checked before ingestion, use or redistribution.
4. Strategy comparisons include spread, commission, swap/funding, slippage and other applicable costs; sample size, out-of-sample and frozen holdout are disclosed.
5. Model validation is independent from model development; drift, rollback and retirement criteria are recorded.
6. Scenario fixtures are labeled synthetic and cannot be presented as live market facts.
7. Local hash-chained files are not described as production-immutable storage.

## Integration map

- Existing four divisions and twelve departments remain the canonical operating baseline.
- Existing six implemented research halls remain unchanged.
- Seven financial institutions, twelve target market halls and twenty C01–C20 controls remain the ecosystem target taxonomy.
- G01–G14 are cross-cutting service lines mapped to those controls, not fourteen new autonomous departments.
- Existing broker, data quality, analysis, market structure, evidence ledger, council and strategy validation modules remain in place; no destructive legacy deletion is performed in this phase.

## Acceptance and test plan

Run:

```bash
python -m unittest mgx.tests.test_governance_control_plane -v
python -m unittest discover -s mgx/tests -v
```

Tests verify unique capability contracts, role restrictions, fail-closed sensitive actions, veto priority, evidence/quality gates, conflict handling and separation of duties.

## Remaining production gates

- authenticated identity provider and MFA where appropriate;
- signed, action-scoped, expiring approval tokens with nonce/replay protection and durable atomic consumption;
- integration tests proving no API/worker/UI/EA bypass;
- protected append-only storage, independently anchored checkpoints and tested backups;
- real source licensing, provenance and quality adapters;
- independently reviewed historical and out-of-sample strategy validation;
- legal review before any public exchange, brokerage, custody, settlement, payment or advisory activity;
- MetaEditor compile, MT5 Strategy Tester and broker demo evidence before any EA deployment claim.

No live orders, account credentials, broker connections, external data services, paid services, hosting or domain are introduced.
