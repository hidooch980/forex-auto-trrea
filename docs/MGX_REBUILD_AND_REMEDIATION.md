# MGX rebuild and remediation plan

## Current release boundary

Research-only. Live execution remains disabled. Council-network and Intelligence League documents describe architecture and tested foundations, not proof that autonomous councils, feeds or detectors are deployed.

## Work completed in this branch

- Provider-neutral canonical asset metadata validator with fail-closed checks.
- Expanded registry tests for malformed types, duplicate IDs, timezone errors, contract identity, quarantined assets and incomplete top-N snapshots.
- Action-scoped governance primitive requiring verified, unexpired human approval for sensitive actions.
- Unconditional live-order denial in the MGX research foundation.
- Binary Brier scoring utility, forecast metadata validation and six crisis-scenario specifications.
- Dedicated GitHub Actions workflow for deterministic MGX tests.

## Important implementation limits

- Governance is not yet integrated into every legacy UI, API, worker, scheduler or broker pathway.
- The trusted approval verifier must be implemented by a protected application boundary; a client assertion is not authorization.
- Crisis scenarios are catalogued test specifications, not live monitoring or simulation engines.
- Forecast scoring is a primitive; it is not a validated model leaderboard or evidence of predictive edge.
- No live data, paid API, credentials, autonomous agent fleet or order execution was added.

## Defect register

| ID | Defect / gap | Severity | Remediation | Acceptance evidence |
|---|---|---|---|---|
| MGX-001 | Asset ticker mistaken for canonical identity | Critical | Network/contract/venue-aware identity | Collision tests |
| MGX-002 | Broker suffix lost during normalization | High | Preserve provider-native symbol | Real catalogue mapping tests |
| MGX-003 | Incomplete top-N appears complete | Critical | Count only active, uniquely ranked assets | Missing/quarantined/duplicate rank tests |
| MGX-004 | Ambiguous timestamps | Critical | Require UTC-aware timestamps | Naive/offset tests |
| MGX-005 | News sentiment mistaken for fact | High | Claim-level provenance and source class | Rumor/source-outage tests |
| MGX-006 | Councils self-confirm one another | High | Independent critic and conflict separation | Adversarial disagreement tests |
| MGX-007 | Strategy metrics biased by leakage/overfit | Critical | Point-in-time data, walk-forward, frozen holdout | Leakage injection tests |
| MGX-008 | Risk preview mistaken for execution enforcement | Critical | Integrate deny-by-default policy at every action boundary | Bypass and restart tests |
| MGX-009 | Partial exits double-counted | High | Position lifecycle reconciliation | Broker-ledger fixtures |
| MGX-010 | Recovery behavior unproven | Critical | Idempotency, restart and restore drills | Failure-injection evidence |
| MGX-011 | Forecast league vulnerable to hindsight edits | High | Append-only forecast records | Mutation/versioning tests |
| MGX-012 | Crisis lab scenarios mistaken for live detection | High | Explicit scenario runner status and provenance | Historical/synthetic separation tests |
| MGX-013 | Human approval represented as a reusable boolean | Critical | Action-scoped, expiring evidence and trusted verifier contract | Scope, expiry, forged-record and verifier-failure tests |
| MGX-014 | Legacy side-effect paths may bypass policy primitive | Critical | Inventory and integrate every API/UI/worker/broker boundary | Per-path negative integration tests |

## Release gates

- **G0 Identity:** instruments originate from actual provider/broker catalogues.
- **G1 Data:** freshness, completeness, timestamp, duplicate and provenance checks pass.
- **G2 Research:** chronological evaluation, realistic costs and leakage controls pass.
- **G3 Risk:** independent risk engine denies unsafe and incomplete cases.
- **G4 Operations:** restart, outage, backup and restore drills pass.
- **G5 Security:** secrets, authentication, authorization, audit retention and independent review pass.
- **G6 Shadow:** extended forward observation without order permissions.
- **G7 Human release:** explicit owner approval after all evidence is reviewed.

A failed gate blocks promotion. Passing unit tests does not establish trading performance, production readiness or safety.

## Explicit non-goals

- No generated list of supposedly live Forex pairs or crypto top-100 assets.
- No fabricated prices, trades, trader histories, exchange liquidity or institutional order flow.
- No paid API, new hosting, SaaS, broker account or credential connection without explicit approval.
- No live order placement or enabling of execution flags in this rebuild.
