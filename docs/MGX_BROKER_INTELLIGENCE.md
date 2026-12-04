# MGX Broker Intelligence & Due Diligence

## Mission
Build an evidence-first broker research capability for Forex/CFD and, where relevant, crypto venues. It supports later selection and configuration of the local MetaTrader 5 Expert Advisor. It is not a broker, exchange, regulator, rating agency or recommendation service.

## Operating stages
1. **Discovery (future):** collect candidate broker brands and their exact regulated legal entities, countries served, account types and official MT5 server/platform availability. Discovery does not imply approval.
2. **Identity and regulatory verification:** verify the legal entity, license number, regulator register entry, permissions, client jurisdiction, warnings, restrictions and clone-firm risk using primary regulator sources.
3. **Terms and client protection:** review client-money segregation, compensation scheme eligibility and limits, negative-balance protection, insolvency terms, complaints route, withdrawal rules and contract entity. Do not assume protection applies across all jurisdictions or products.
4. **Trading conditions:** capture account type, minimum deposit, leverage and margin policy, stop-out, margin call, instruments, contract size, tick size/value, lot min/max/step, trading hours, swaps, commissions, spreads, financing, inactivity/conversion fees, execution model and order restrictions.
5. **Execution quality:** measure demo execution using timestamped bid/ask snapshots, spread distribution, slippage, rejects, requotes, partial fills, latency and outages. Broker marketing claims are not measured results.
6. **Operational review:** assess deposit/withdrawal channels, processing times, support, dispute handling, platform availability, account security and operational resilience.
7. **Independent challenge:** a separate reviewer challenges source quality, conflicts of interest, missing information and optimistic assumptions.
8. **Decision:** classify as blocked, insufficient evidence, conditional review or research-only candidate. No automatic broker approval or live account connection.

## Broker Think Tank council structure

The broker research council is a proposed logical group of specialist responsibilities, not a claim that autonomous agents or human reviewers are already staffed or running. Each dossier gets a named accountable owner and an independent reviewer.

1. **Council Chair / Dossier Owner:** owns scope, jurisdiction, evidence completeness and final research packet.
2. **Regulatory & Licensing Analyst:** verifies legal entity, license, regulator register, permitted activities and restrictions.
3. **Jurisdiction & Client-Protection Counsel:** maps the entity serving the client, client-money segregation, compensation eligibility and negative-balance rules.
4. **Financial Strength Analyst:** reviews audited statements, capital, insolvency disclosures and parent/subsidiary structure.
5. **Execution Quality Analyst:** evaluates execution model, slippage, rejects, requotes, partial fills, latency and outages using measured samples.
6. **Pricing & Contract Analyst:** compares spreads, commission, swaps, financing, conversion, inactivity and withdrawal fees, plus contract specifications.
7. **MT5 & Platform Engineer:** verifies exact server/platform availability, account modes, symbol naming, filling modes, terminal metadata and EA restrictions.
8. **Funding & Withdrawal Analyst:** checks deposit/withdrawal methods, fees, limits, processing windows and documented dispute outcomes.
9. **Complaints & Reputation Analyst:** monitors regulator notices, enforcement, complaints patterns and impersonation/clone warnings; social posts remain leads, not proof.
10. **Adversarial Reviewer / Independent Judge:** challenges favorable claims, identifies missing evidence and conflicts, can veto the dossier's recommendation.

### Required review protocol
- Separate verified fact, broker claim, third-party claim, user report, inference and unknown.
- Regulatory analyst and jurisdiction counsel must independently sign off the entity/jurisdiction match.
- Execution and withdrawal claims require test method, sample size, period, account type and symbol coverage.
- Adversarial reviewer must produce a counter-case and list unresolved objections.
- The chair cannot overrule a hard-stop finding; only new primary evidence and a documented re-review can change it.
- Output statuses are limited to BLOCKED_HARD_STOP, INSUFFICIENT_EVIDENCE, CONDITIONAL_REVIEW_REQUIRED and RESEARCH_ONLY_CANDIDATE. A human owner decides whether to proceed to demo testing; no council score authorizes live trading.

## Evidence contract
Each claim must carry:
- unique evidence ID, title, source type, HTTPS URL and checked-at UTC timestamp;
- publication/effective date where available;
- exact legal entity, jurisdiction and product scope to which it applies;
- captured document hash where a document snapshot is retained;
- reviewer, extraction date, confidence and any conflict/contradiction notes in the future full dossier.

Source hierarchy:
1. Official regulator registers, warning lists, sanctions and legal instruments.
2. Broker legal agreements, product disclosures, fee schedules and audited reports.
3. Independent execution/withdrawal tests with disclosed method and sample.
4. Reputable independent complaints datasets and user reports as leads only.

A user report or affiliate article cannot prove licensing. An old screenshot cannot prove current status. Conflicting sources remain visible and trigger review; do not silently choose the favorable claim.

## Scoring rubric (research triage, not safety certification)

| Criterion | Weight |
|---|---:|
| Exact legal entity, license and client-jurisdiction match | 20 |
| Client funds protection and compensation applicability | 12 |
| Withdrawal reliability and terms | 12 |
| Negative balance protection | 7 |
| Execution quality and order handling | 12 |
| Total cost transparency | 9 |
| Instrument and contract specification quality | 8 |
| MT5 platform/server compatibility | 7 |
| Complaints, warnings and enforcement history | 7 |
| Support and dispute resolution | 6 |
| **Total** | **100** |

- Verified pass/fail findings require referenced evidence; unknown is never treated as pass.
- Evidence older than 365 days becomes unknown in the current scoring run and must be rechecked.
- Score is the share of passed weight among the assessed pass/fail weight; coverage is the weight with current evidence. Always display both.
- Below 70% coverage: **INSUFFICIENT_EVIDENCE**.
- Any verified hard-stop failure for legal-entity/license match, withdrawal reliability or serious complaints/enforcement: **BLOCKED_HARD_STOP**.
- Other verified failures with sufficient coverage: **CONDITIONAL_REVIEW_REQUIRED**.
- A high score is only **RESEARCH_ONLY_CANDIDATE**. It is not an endorsement, legal opinion or guarantee of withdrawal, execution or solvency.

## Hard-stop examples
- License number or legal entity cannot be matched in the regulator's official register.
- The broker brand is impersonating a regulated firm or appears on an official warning list.
- The legal entity serving the user's country differs from the entity advertised.
- Confirmed insolvency, revoked/suspended authorization or material enforcement that makes the proposed use unacceptable.
- Credible, corroborated systemic withdrawal failures or contract terms that prevent the intended use.
- Sanctions or legal restrictions that prohibit the contemplated relationship.

A hard stop requires a source and human review. Absence of a warning is not proof of safety.

## MT5 future handoff
The module creates a schema-versioned integration contract, not a connection. It intentionally exports:
- exact broker brand/legal entity/jurisdiction/regulator/license identity;
- due-diligence status, score, coverage and timestamp;
- demo-test and owner-approval flags;
- empty instrument specifications until verified from the user's actual broker terminal.

The contract always sets `enabled=false`, all account/order permissions false and contains no credentials. Later integration must compare each symbol's live terminal metadata with a reviewed instrument map: exact broker symbol, contract size, digits, tick size/value, min/max/step volume, stops/freeze levels, filling modes, trading sessions, margin and swap settings. Any mismatch or missing value blocks new entries. Broker-specific profile must never override authoritative live terminal metadata.

Future MT5 integration gates:
1. exact legal entity and account jurisdiction verified;
2. broker server and account type manually selected in MT5;
3. instrument map captured from that terminal and reviewed;
4. demo matrix passed across symbols, account modes, partial fills, rejects, disconnects and rollovers;
5. risk policy reviewed independently;
6. action-scoped human approval for account connection and separately for live execution.

No passwords, investor passwords, API keys, account numbers or tokens belong in GitHub or broker profiles.

## Current implementation status
- Provider-neutral evidence model, weighted scoring, stale-evidence handling, hard-stop statuses and disabled MT5 handoff are implemented in `mgx/brokers.py`.
- Deterministic tests use explicitly synthetic test-only evidence. They do not evaluate any real broker.
- No broker names have been scored, no regulator website has been queried by this module, no account is connected, and no EA behavior is changed by a broker profile.
