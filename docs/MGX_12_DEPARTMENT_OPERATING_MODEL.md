# MGX — 12-Department Operating Model

## Status and scope
This defines an operating model and software registry for twelve specialist departments. It does not claim that autonomous departments, human staff or AI agents are deployed. All outputs remain research-only; no department can authorize live orders.

## Organization
- Owner and final approver: user.
- Central coordinator: ARIAN PRIME; coordinates work but cannot override independent audit veto.
- Independent Risk & Audit: separate stop authority.
- Four groups: Elite Traders, Think Tank, World Intelligence, Capital Command.

## Department charter
Every department requires an accountable lead, domain researcher, data steward, independent critic, audit reviewer, explicit input/output contract, provenance, versioned methods, acceptance gates, prohibited actions, escalation path and immutable run identifier.

| ID | Department | Mandate | Core deliverable |
|---|---|---|---|
| D01 | Market Structure & Price Action | Swings, structure, OB, supply/demand, trendlines | Point-in-time structure and zone report |
| D02 | Quantitative Research & Statistics | Statistical validity, dependence, calibration | Robustness and statistical report |
| D03 | Market Data & Quality | Provenance, gaps, anomalies, timestamp integrity | Validated data envelope / quarantine |
| D04 | Liquidity & Execution Research | Spread, slippage, rejects, latency, total costs | Stratified execution-cost report |
| D05 | Macro & Fundamental Research | Rates, inflation, growth, policy, cross-asset drivers | Sourced macro scenarios |
| D06 | Technical Pattern Research | Indicators, Fibonacci, patterns, parameters | Versioned pattern-candidate report |
| D07 | World Intelligence & News | Geopolitics, official releases, news verification | Sourced event brief |
| D08 | Crypto & Digital Asset Research | Token identity, protocol, on-chain and venue risks | Canonical asset dossier |
| D09 | Broker Due Diligence | Exact legal entity, regulator, protections, execution evidence | Evidence-backed broker dossier |
| D10 | Portfolio & Capital Risk | Exposure, correlation, leverage, drawdown, stress | Risk report and no-trade flags |
| D11 | Strategy Validation & Research Lab | Replay, walk-forward, frozen holdout and costs | Reproducible validation report |
| D12 | Security, Governance & Independent Audit | Approval, access control, audit trail and veto | Governance findings and veto record |

## Separation of duties
- A thesis proposer cannot be its sole reviewer.
- Department leads cannot waive data-quality or security gates.
- The coordinator cannot override independent audit veto.
- Risk may block a candidate even when other departments agree.
- Majority vote cannot turn missing evidence into verified evidence.
- READY_FOR_REVIEW is not trade approval or deployment status.

## Standard output envelope
Every output includes department ID, instrument and venue, timeframe, as-of UTC, source and dataset IDs, data-quality status, method and parameter versions, evidence references, assumptions, contradictory evidence, limitations, run ID, reviewer and disposition: ACCEPT_FOR_REVIEW, REJECT, NO_TRADE or INSUFFICIENT_EVIDENCE.

## Workflow
1. D03 validates and quarantines input before analytical use.
2. Domain departments produce independent reports.
3. D02 and D11 test statistical and historical validity.
4. D04 evaluates execution costs; D10 aggregates portfolio risk.
5. D12 independently reviews governance, provenance and bypass risks.
6. ARIAN PRIME coordinates the dossier; the user remains final approver for sensitive actions.
7. Live trading remains disabled; no approval in this model enables live orders.

## Dependencies
- D01 depends on D03 and D04; D02 on D03 and D12; D04 on D03 and D09.
- D05 depends on D07 and D03; D06 on D01 and D03; D07 on D03.
- D08 depends on D03, D07 and D12; D09 on D04 and D12.
- D10 depends on D02, D03 and D04; D11 on D02, D03, D04 and D10.
- D12 is independent and must not be subordinate to the coordinator.

## Agent policy
Roles are logical responsibilities, not deployed-agent counts. Future agents require capability boundaries, tool permissions, audit identity, tests, failure modes and human escalation. Proposer and independent reviewer identities must remain separate.

## Acceptance criteria
- Exactly twelve unique department IDs.
- Every department has an accountable role, non-empty inputs/outputs, at least four distinct roles and acceptance gates.
- Dependencies reference known departments and contain no self-dependency.
- Unknown departments, blocked dependencies, failed gates or missing evidence fail closed.
- No department exposes order permissions or broker credentials.
- Synthetic tests validate registry structure only, not analytical performance or real-world readiness.

## Implementation
- mgx/departments.py: typed department registry and fail-closed readiness classification.
- mgx/tests/test_departments.py: structural and fail-closed tests.
- Run: python -m unittest mgx.tests.test_departments -v