# MGX OMNIBRAIN — Completion Gates & Independent Audit Register

**Scope:** Complete the research think tank only.  
**Current posture:** Local research orchestration, deterministic validation and shadow-only.  
**Authority:** Human Owner; D12 independent risk/security/audit veto remains non-overridable.  
**Not claimed:** Deployed autonomous agents, live market feed, broker connectivity, investment advice or live execution.

## 1. What is implemented

- 24 specialist research desks mapped to 12 canonical departments.
- Four divisions, six market halls, ten shared councils/services and dynamic currency/instrument council blueprints.
- 36 reusable role blueprints (12 departments × 3 roles); these are templates, not running agents.
- 12-stage research workflow and mandatory quantitative, portfolio-risk and security desk coverage.
- Four-sided debate roles: bull, bear, adversarial critic and independent judge.
- Evidence envelope with UTC timestamp, source/evidence references, dataset hash, quality status, license basis and fact/interpretation separation.
- Research run, desk output, task status and forecast lifecycle persisted to the local Phase 3 append-only journal.
- Forecast scoring against a declared baseline with Brier score and minimum-sample warnings.
- Control Center registry and dashboard APIs with existing local role guards.
- Journal-backed metrics/dashboard now page through the full event history; a regression test covers more than 1,000 events.
- Forecast resolution now requires a later timestamp and source IDs distinct from the original forecast source IDs; conflicting retries fail closed.

## 2. Completion register

| Gate | Required completion evidence | Current status |
|---|---|---|
| G01 — Canonical organization | Unique departments, desks, council IDs and ownership | Source implemented; CI tested |
| G02 — Evidence provenance | Source registry resolves publisher, original URL/document, publication time, license, corrections and ownership independence | Partial: IDs and envelope validation exist; source identity/independence is not yet verified |
| G03 — Desk output contracts | Typed per-desk schema with claim-to-evidence mapping, contrary evidence, uncertainty, method version and invalidation conditions | Partial: generic result object requires evidence IDs and limitations |
| G04 — Four-sided deliberation | Persisted bull/bear/critic/judge reports; dissent retained; judge cannot override D12 | Blueprint/workflow defined; complete persisted debate protocol not yet implemented |
| G05 — Synthesis record | One reproducible synthesis object linked to run, desk outputs, evidence, dissent, risk findings and disposition | Not implemented as a complete persisted artifact |
| G06 — Independent D12 authority | Separate authenticated identity, separation-of-duty checks, signed veto/release record and direct Owner escalation | Not implemented; caller-supplied booleans/actor references are not proof of D12 identity |
| G07 — Forecast calibration | Complete history, declared baselines, horizon/asset/regime cohorts, calibration curves, uncertainty intervals and drift checks | Partial: Brier vs baseline and a 30-observation minimum warning; 30 is not proof of statistical power |
| G08 — Task lifecycle integrity | Atomic state transitions under concurrency, replay-safe IDs and complete audit history | Partial: append-only and idempotent transitions exist; concurrency/CAS hardening remains |
| G09 — Identity and permissions | MFA/IdP, signed scoped approvals, expiry, nonce/replay protection and least-privilege service identities | Not implemented; local session roles only |
| G10 — Journal resilience | Restart/recovery, backup restore, independent protected checkpoints and tamper response | Local SQLite chain and verified local backup exist; external protected checkpoint is outstanding |
| G11 — Control Center | Read-only registry, run history, evidence completeness, dissent, blocked tasks, calibration and audit health | Partial: registry/dashboard/task/forecast counts exist; full research dossier and synthesis views remain |
| G12 — Operational staffing | Each future agent has model/runtime, tool allowlist, identity, evaluation, monitoring, budget and escalation | Not implemented; all agent roles remain blueprints |

## 3. Mandatory research output contract

A complete desk report must contain:

1. Run ID, desk ID, analyst/reviewer identity and method version.
2. Subject, asset class, exact instrument/venue, timeframe and UTC as-of time.
3. Dataset hash and source/evidence references.
4. Claims separated into fact, interpretation, hypothesis and forecast.
5. Bullish, bearish and base cases where relevant.
6. Evidence supporting and contradicting each material claim.
7. Confidence with a defined calibration basis; no unsupported precision.
8. Invalidation conditions, missing data and explicit limitations.
9. Event, liquidity, execution-cost, counterparty and portfolio-risk flags as applicable.
10. A disposition such as INSUFFICIENT_EVIDENCE, CONFLICTED_NO_TRADE, BLOCKED_BY_RISK_OR_AUDIT or READY_FOR_HUMAN_REVIEW.

A desk must abstain when its evidence contract is not met. The number of desks agreeing is not a substitute for source quality or independent evidence.

## 4. Non-negotiable independence rules

- The proposer cannot independently review their own work.
- The synthesis judge cannot act as the independent D12 veto officer.
- ARIAN PRIME coordinates and routes; it cannot edit away dissent or clear a veto.
- D12 reports directly to the Owner and can stop a research workflow.
- The Owner's approval cannot override a D12 veto.
- A source count is not an independence test: multiple URLs may belong to one publisher or repeat the same upstream source.
- A forecast resolution must use evidence collected after the forecast and must not silently reuse the forecast's source set.
- Corrections append a new record; previous forecasts, reports and reviews remain intact.

## 5. Release acceptance checklist

A think-tank release candidate is not complete until all of the following are true:

- [ ] Every desk has a typed, versioned output schema and a negative test suite.
- [ ] Every research run has a reproducible evidence snapshot and source-rights record.
- [ ] Bull/bear/critic/judge reports and minority dissent are persisted separately.
- [ ] Synthesis is deterministic from pinned inputs and records every missing/blocked desk.
- [ ] D12 identity and veto are enforced by a separate authenticated principal, not a boolean supplied by the requester.
- [ ] Concurrent task transitions and forecast resolution are race-tested.
- [ ] Forecast calibration is segmented by horizon, asset class and regime and reports uncertainty.
- [ ] Journal pagination, integrity, backup, restore and recovery tests pass.
- [ ] Control Center shows evidence completeness, disagreements, D12 status and stale/blocked work.
- [ ] Exact-head CI passes and the Owner reviews the release report.
- [ ] No live execution, paid provider, public publishing or irreversible action is enabled by the release.

## 6. Current blockers and truthful capability labels

- **Source Implemented / CI Tested:** deterministic contracts and tests in this repository.
- **Not Implemented:** authenticated D12 identity, MFA/IdP, signed owner approvals, full synthesis artifact, full independent source registry and autonomous agent runtime.
- **Not Connected:** external market/news feed and broker account.
- **Not Verified:** desktop MetaEditor compilation, MT5 terminal operation, demo-account behavior and production runtime.
- **Disabled:** live orders and autonomous capital allocation.

GitHub Actions success proves the tested source on the exact commit passed CI. It does not prove deployment, independent source quality, actual agent staffing, market-data connectivity or trading performance.
