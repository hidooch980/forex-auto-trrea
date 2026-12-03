# MGX rebuild and remediation plan

## Current release boundary

Research-only. Live execution remains disabled. The council-network document
is an architecture proposal, not evidence that councils, feeds or autonomous
agents are deployed. The repository README and finalization checklist remain
the authority for existing implementation status.

## Work completed in this change

- Added a provider-neutral canonical asset metadata validator.
- Added deterministic tests for malformed identities, duplicate instruments,
  timestamp errors and incomplete top-100 snapshots.
- Added an implementation contract separating real provider data from
  synthetic test fixtures.
- No existing execution, risk, account, deployment or credential behavior was
  changed.

## Rebuild architecture

1. **Identity layer** — canonical asset IDs; provider-native symbol mapping;
   venue, network and contract identity; versioned instrument specifications.
2. **Evidence layer** — source registry, provenance hashes, UTC event and
   ingestion timestamps, stale-data detection, point-in-time storage.
3. **Council layer** — versioned council templates instantiated only from
   validated active assets. Each council has seven bounded roles: owner,
   fundamental/protocol, technical, quantitative, news/event, liquidity/
   execution-constraints, independent critic.
4. **Debate layer** — bull case, bear case, adversarial review and independent
   risk verdict. HOLD / NO-TRADE / INSUFFICIENT-EVIDENCE are first-class results.
5. **Risk layer** — portfolio-wide exposure, currency and cross-asset
   correlation, spread/slippage, event blackout, drawdown, liquidity and
   account-isolation checks.
6. **Research layer** — versioned strategy specs, chronological splits,
   walk-forward, frozen holdout, realistic costs, multiple-testing correction,
   shadow tracking and calibrated forecast evaluation.
7. **Governance layer** — least privilege, human approval, immutable audit
   records, backup/restore drills, kill switch and independent release review.

## Defect register

| ID | Defect / gap | Severity | Remediation | Acceptance evidence |
|---|---|---|---|---|
| MGX-001 | Asset ticker can be mistaken for canonical identity | Critical | Network/contract/venue-aware identity | Duplicate and collision tests |
| MGX-002 | Broker suffixes can be lost during normalization | High | Preserve provider-native symbol separately | Real catalogue mapping tests |
| MGX-003 | Incomplete top-100 list may look complete | Critical | Exact count and rank coverage gate | Missing/duplicate rank tests |
| MGX-004 | Provider timestamps may be ambiguous | Critical | Require timezone-aware UTC timestamps | Naive/stale/future timestamp tests |
| MGX-005 | News sentiment could be mistaken for verified fact | High | Evidence class, source provenance and independent calendar gate | Source outage and rumor tests |
| MGX-006 | Council output may be correlated or self-confirming | High | Independent critic and conflict-of-interest separation | Adversarial disagreement tests |
| MGX-007 | Strategy metrics can be biased by leakage/overfit | Critical | Point-in-time data, walk-forward and frozen holdout | Leakage injection tests |
| MGX-008 | Risk preview may be mistaken for execution-side enforcement | Critical | Persistent execution-side policy gate before any live design | Deny-path and restart tests |
| MGX-009 | Trade journal may double-count partial exits | High | Position lifecycle reconciliation | Broker-ledger reconciliation fixtures |
| MGX-010 | Recovery behavior not proven | Critical | Idempotency, restart recovery and restore drills | Failure-injection evidence |

## Required release gates

- **G0 — Identity:** all instruments originate from actual provider/broker catalogues.
- **G1 — Data:** freshness, completeness, timestamp, duplicate and provenance checks pass.
- **G2 — Research:** reproducible chronological evaluation and realistic costs.
- **G3 — Risk:** independent risk engine denies unsafe and incomplete cases.
- **G4 — Operations:** restart, outage, backup and restore drills pass.
- **G5 — Security:** secrets, authentication, authorization, audit retention and
  independent review pass.
- **G6 — Shadow:** extended forward observation without order permissions.
- **G7 — Human release:** explicit owner approval after all evidence is reviewed.

A failed gate blocks promotion. Passing unit tests alone does not establish
trading performance, production readiness or safety.

## Explicit non-goals

- No generated list of supposedly live Forex pairs or crypto top-100 assets.
- No fabricated prices, trades, trader track records, exchange liquidity or
  institutional order flow.
- No paid API, new hosting, SaaS, broker account or credential connection
  without explicit approval.
- No live order placement or enabling of execution flags in this rebuild.
