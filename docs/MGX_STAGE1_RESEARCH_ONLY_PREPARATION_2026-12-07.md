# MGX Stage 1 — Online Research-Only Preparation

**Date:** 2026-12-07  
**Stage:** 1 — online research only  
**Execution posture:** DISABLED  
**Broker account access:** DISABLED  
**Order routing:** DISABLED  
**Provisioning / paid services:** NOT AUTHORIZED  
**Status:** Source-side preparation only; not deployed and not online.

## 1. Stage 1 objective

Prepare MGX to ingest licensed FX/crypto market observations and licensed news/calendar events, persist provenance, run deterministic research and display evidence and WAIT/NO TRADE decisions. Stage 1 must not read broker credentials, reconcile broker accounts, create orders, or expose an order-routing interface.

This document is a preparation contract. It does not create infrastructure, credentials, vendor accounts, DNS, a database service, or a running worker.

## 2. Strict scope boundary

### Allowed in Stage 1
- Public or licensed market-data ingestion within the provider's contract and usage rights.
- Separate news/economic-calendar ingestion within the provider's contract and usage rights.
- Explicit provider identity, instrument mapping, event time, receive time, sequence/revision, schema/source version and payload digest.
- Data-quality validation, stale/conflict detection, source-health monitoring and quarantine.
- Durable research journal, point-in-time replay, deterministic analysis and evidence-based council summaries.
- Research dashboard displaying freshness, source health, coverage, provenance, analysis and dissent.
- Alerts about feed health and research pipeline failures; no trading instructions are sent to a broker.

### Prohibited in Stage 1
- Broker login, trading password, investor password, account balance/equity/positions or account identifiers.
- Order, modify, close, copy-trade or other trade execution endpoints.
- EA decision-envelope delivery or remote execution bridge.
- Live-trading credentials, deposit/payment, subscription purchase, paid API signup or hosting provisioning without separate owner approval.
- Unlicensed redistribution or storage of provider data.
- Fabricated prices, candles, news, symbols, fills, source status, uptime or test results.
- Treating a strategy score or council vote as a trade authorization.

Any unexpected broker/account field, unknown provider, invalid signature, invalid entitlement, missing timestamp, stale record, symbol mismatch, conflicting revision, incomplete batch or source-health failure must fail closed and produce a rejected/quarantined result or WAIT / NO TRADE.

## 3. Existing repository foundations (offline only)

| Area | Existing foundation | Stage 1 work still required |
|---|---|---|
| GFIMAC | `mgx/gfimac.py`, source contracts, quality/fusion tests | Bind reviewed vendor contracts to actual adapters; verify entitlement and feed semantics |
| Provider boundary | `mgx/provider_adapter.py` | Provider-specific clients, authentication, rate limiting, reconnect/backoff and contract tests |
| Persistence | `mgx/integrated_store.py`, Phase 3 and source-health journals | Provision approved durable database, migrations, encrypted backups and restore drills |
| MIEDS | `mgx/mieds.py`, opportunity scanner and tests | Schedule point-in-time scans over accepted persisted observations |
| Research pipeline | `mgx/research_pipeline.py` and council/strategy contracts | Wire all mandatory stages and persist complete decision provenance |
| Control Center | Local FastAPI application and readiness foundations | Deploy TLS-only research UI with production identity, MFA, RBAC and security controls |
| Operations | Local health/source state primitives | Live probes, metrics, logs, alerts, worker ownership and incident runbooks |

A Python module, unit test, local API or SQLite journal is not proof of an online service or live provider connection.

## 4. Target Stage 1 data flow

1. **Provider entitlement check:** confirm the provider, product, symbols, history depth, permitted use/retention/redistribution, rate limits, SLA, API version and region restrictions.
2. **Read-only market adapter:** retrieve FX/crypto observations only; never request account endpoints. Preserve original timestamps and provider sequence/revision.
3. **Independent news adapter:** ingest event identity, publisher/source, event timestamp, timezone, currency/asset relevance, impact classification as supplied by source, revision/correction and rights metadata.
4. **Normalization:** map provider symbols to the canonical MGX instrument registry. Never guess aliases or silently map ambiguous instruments.
5. **Quality gate:** validate schema, numeric finiteness, bid/ask and OHLC invariants where applicable, time ordering, freshness, duplicates, gaps, session/market state, source contract and revision conflicts.
6. **Quarantine:** persist rejected payload digest and reason without promoting it into research. Never silently discard a conflict.
7. **Durable journal:** append accepted observations and provenance idempotently; record provider and adapter versions and ingestion time.
8. **Research workers:** run MTF, geometry/lines, regime, news/macro, opportunity scan, strategy validation and council review against a frozen point-in-time snapshot.
9. **Risk and governance:** retain independent veto. Missing, stale, conflicted or insufficient evidence yields WAIT / NO TRADE.
10. **Research UI:** show source freshness, instrument coverage, missing data, rejected batches, worker lag, evidence, dissent and decision status. UI has no broker or order controls.

## 5. Required normalized event envelope

Every accepted market/news record must preserve, where applicable:

- `record_id` and idempotency key
- `provider_id`, `source_contract_id`, reviewed source revision
- `adapter_id`, adapter version and provider API/schema version
- canonical instrument ID, provider symbol and asset class
- category (quote, candle, news, economic event, etc.)
- event time in UTC and receive time in UTC; processing time separately
- provider sequence/revision and correction/cancellation linkage
- raw payload digest; raw payload only where contractually permitted
- rights/entitlement basis and retention classification
- quality status, validation outcomes and quarantine reason
- ingestion batch/request ID and pipeline run ID

Do not replace provider event time with receive time. Do not infer missing timestamps or revisions.

## 6. Required worker behavior

- Bounded retries with exponential backoff and jitter; respect provider Retry-After/rate limits.
- Circuit-break on authentication, entitlement, schema or repeated provider failures.
- Backpressure and bounded queues; no unbounded memory accumulation.
- Idempotent writes and duplicate suppression.
- Dead-letter/quarantine for malformed or conflicting records.
- Restart recovery from the last durable checkpoint; replay must not duplicate accepted records.
- UTC clock synchronization and monitoring of clock skew.
- Graceful shutdown and safe restart; no partial batch promotion.
- Worker health is distinct from provider health and data freshness.
- If source health cannot be proven, mark it unknown/unhealthy and block dependent research promotion.

## 7. Stage 1 security baseline

- Separate least-privilege service identities for market, news, journal, worker and dashboard.
- Provider secrets only in an approved secret manager/runtime injection; never GitHub source, Actions logs, artifacts, Android package or EA binary.
- Egress allow-list restricted to explicitly approved provider endpoints.
- TLS certificate and hostname verification; no disabled verification or hard-coded IP bridge.
- No broker endpoints or account data scopes in Stage 1.
- Dashboard MFA, RBAC, secure cookies, CSRF, CSP, rate limits, session revocation and security headers.
- Encrypt data at rest and in transit; define data retention and deletion according to provider rights.
- Redact credentials and sensitive payloads from logs.
- Immutable audit of configuration changes and approvals.
- Backups encrypted, access controlled, off-device and restore-tested.
- Emergency research stop defaults active on uncertainty. It halts ingestion/promotion; it is not an order-management kill switch because no order route exists.

## 8. Stage 1 acceptance tests

All tests must be run against the exact release artifact and documented with timestamp, commit, environment and evidence. Unit tests alone are insufficient.

| Test | Pass condition |
|---|---|
| No-secret repository scan | No credentials, tokens, private keys or account data in source/history/artifacts |
| No broker-egress test | Runtime network policy blocks broker/account endpoints; no account scopes requested |
| Entitlement test | Unreviewed, expired or insufficient rights blocks source activation |
| Authentication test | Invalid/expired credentials fail closed without leaking secrets |
| Schema drift | Unknown schema/version is quarantined, not guessed |
| Staleness | Old quote/news events are rejected for dependent analysis |
| Timestamp integrity | Future, malformed, out-of-order and timezone-ambiguous times are rejected |
| Symbol mapping | Unknown/ambiguous symbols are rejected |
| Duplicate/replay | Replayed batch does not create duplicate accepted events |
| Revision conflict | Conflicting revisions are quarantined and dependent research becomes WAIT |
| Partial batch | Incomplete batch is never promoted as a complete snapshot |
| Provider outage | Circuit breaker, freshness alert and WAIT behavior activate |
| Restart recovery | Worker resumes from durable checkpoint without duplicate promotion |
| Journal integrity | Hash-chain verification and backup restore succeed |
| Pipeline provenance | Each research result links to exact source revisions, as-of time and pipeline/strategy versions |
| Fail-closed research | Missing/stale/conflicted required input produces WAIT / NO TRADE |
| Dashboard security | MFA/RBAC/session/CSRF/CSP/rate-limit checks pass |
| No execution path | No order API, broker credentials, EA command channel or trade envelope is available |

## 9. External decisions required before provisioning

These are deliberately not inferred or selected by this preparation:
1. Always-on runtime provider and region.
2. Monthly total-cost ceiling, billing owner and approval for recurring charges.
3. FX/crypto market-data vendor and exact products/entitlements.
4. News/economic-calendar vendor and exact products/entitlements.
5. Retention and permitted storage/redistribution rights.
6. Database/backup region and operational owner.
7. Dashboard access domain/identity provider and incident-response owner.

No provisioning, account creation, paid trial, credential creation or data transmission may occur until those approvals exist.

## 10. Stage 1 completion definition

Stage 1 is complete only when:
- O1–O6 runtime/data/persistence/dashboard/source-health gates in `MGX_WHOLE_SYSTEM_ONLINE_ACTIVATION_GATE_2026-12-07.md` have verified evidence;
- the acceptance tests above pass on a deployed staging/research-only environment;
- data and news rights are documented;
- the research dashboard is reachable over verified HTTPS with MFA/RBAC;
- broker/account connectivity and all order routes are demonstrably absent;
- restore, outage, stale-data and incident drills pass;
- the owner accepts the evidence pack.

Until then the status remains **PREPARED — NOT DEPLOYED — NOT ONLINE**. Stage 1 completion does not authorize demo or live trading.

## 11. Release status record

| Item | Status |
|---|---|
| Source-side Stage 1 contract | Prepared in this document |
| Vendor adapters | Not implemented / not connected |
| Runtime and durable cloud DB | Not selected / not provisioned |
| Licensed live market/news data | Not selected / not connected |
| Research worker deployment | Not deployed |
| HTTPS research dashboard | Not deployed |
| Acceptance tests on deployed runtime | Not run |
| Broker access and order routing | Disabled |
| Live trading | Disabled |
