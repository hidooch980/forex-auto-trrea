# MGX Whole-System Online Activation Gate

**Date:** 2026-12-07  
**Repository baseline:** `713960545888970956c8095ee4d47d54c34ed0a3`  
**Status:** Architecture/code exists in substantial offline form; no production online service is deployed or verified.

## Executive decision

MGX must not be described as live or online today. The repository contains deterministic research services, local SQLite journals, a local Control Center API/dashboard, MT5 CSV ingestion, source-health registries, news schemas and source contracts. These are not a continuously running market-data service.

GitHub Actions is a CI/build system, not a persistent market-data poller, authenticated backend, broker bridge or MT5 terminal. A phone running ChatGPT or GitHub cannot host a continuously operating MT5 Expert Advisor. A live online deployment therefore requires an explicitly selected and provisioned always-on runtime, an authenticated/licensed data source, durable storage, operational monitoring and (for EA execution) a supported Windows MetaTrader 5 terminal.

This document authorizes no purchases, hosting, provider signup, credential creation, broker connection, deployment or trading.

## Existing components and their real boundaries

| Component | Current repository capability | Online gap |
|---|---|---|
| MGX research, councils, MIEDS, GFIMAC, geometry, strategy selection | Python modules and tests | Must be wired into a persistent, scheduled, point-in-time pipeline |
| Market data ingestion | Validated local MT5 CSV importer | No authenticated streaming/polling provider adapter or reconnect loop |
| News intelligence | Schemas and deterministic analysis | No licensed live news/calendar provider or verified event feed |
| Source health | Persisted operator/provider observations and freshness logic | No independently probing live adapters |
| Phase 3 journal | Local SQLite WAL, hash chain, idempotency and restore primitives | No remote durable DB, protected off-device backup or independent checkpoint anchor |
| Control Center | FastAPI local app, sessions, CSRF, roles, readiness endpoints | No deployed TLS endpoint, production identity/MFA, distributed sessions or shared durable emergency stop |
| Portfolio risk | Deterministic preview and EA risk controls | No authenticated broker account/position/equity reconciliation; dashboard preview is not execution enforcement |
| MT5 EA | Source-validated local collector and risk manager; Stage A order path locked | No verified MetaEditor build, terminal test, live account feed or production order bridge |
| Android/PWA | App shell and HTTPS-only navigation | No deployed HTTPS backend; offline shell does not supply live data |

## Target online architecture

1. **Market data plane**
   - Licensed provider adapters for FX quotes/candles and a separate licensed news/economic-calendar feed.
   - Each observation carries provider ID, instrument identity, event time, receive time, sequence/revision, schema version and raw-payload digest.
   - Validate timestamps, symbol mapping, market sessions, bid/ask integrity, duplicate/out-of-order events, rate limits and source health.
   - Reject stale, missing, conflicting, malformed or unlicensed data. Never synthesize prices or news.

2. **Persistent ingestion and research workers**
   - Always-on worker/scheduler with bounded retries, jitter, backpressure, idempotency, dead-letter/quarantine handling and restart recovery.
   - Normalize provider records into the canonical MGX store and append provenance to the journal.
   - Run technical/geometry, multi-timeframe, news/macro, regime, opportunity-ranking and council pipelines only against quality-approved point-in-time data.
   - Publish WAIT / NO TRADE whenever required inputs are absent, stale or conflicted.

3. **Decision and governance plane**
   - Independent risk/compliance veto cannot be overridden by strategy, agent, dashboard or operator role.
   - Human approval is required for sensitive changes. Approvals must be signed, scoped, expiring, single-use and replay-protected.
   - Immutable decision evidence: source versions, as-of time, strategy/model version, assumptions, dissent, risk verdict and final WAIT/BUY/SELL proposal.
   - No automatic model promotion. Shadow mode and frozen out-of-sample validation precede any execution eligibility.

4. **Control Center**
   - TLS-only web/PWA, production identity and MFA, RBAC, session revocation, CSRF, rate limiting, CSP, security headers and audit logging.
   - Show data freshness, source health, analyzed/blocked coverage, current market regime, council votes, risk veto, decision provenance, worker lag and service health.
   - Emergency stop is durable/shared, starts active on uncertainty, requires explicit authorized reset and receives downstream acknowledgement.
   - Dashboard is not itself a broker execution authority.

5. **Account and EA boundary**
   - Start with read-only broker account snapshots and demo account only.
   - Reconcile orders, deals, positions, equity, margin, commissions, fees, swaps and realized/unrealized PnL.
   - EA validates signed, scoped, expiring decision envelopes locally and independently re-runs risk checks; MGX cannot bypass local EA risk veto.
   - Idempotent request IDs, broker retcode handling, partial-fill and uncertain-outcome reconciliation, duplicate suppression and restart recovery are mandatory.
   - Live order routing remains disabled until separate explicit authorization after demo acceptance and independent review.

6. **Security and operations**
   - Secrets are injected from a secret manager/environment at runtime, never committed to GitHub or embedded in APK/EX5.
   - Least-privilege service identities, outbound allow-lists, TLS verification, key rotation, dependency pinning, SBOM, vulnerability scanning and incident runbooks.
   - Encrypted durable database, point-in-time backups, restore drills, off-site immutable backup and independent signed checkpoint.
   - Metrics, structured logs, traces, uptime/lag alerts, data-quality alerts, on-call ownership and incident response.
   - Deploy staging first; promote immutable artifacts by digest; rollback must be tested.

## Mandatory gates before calling MGX online

| Gate | Evidence required | Current status |
|---|---|---|
| O1 Runtime | Selected always-on runtime, region, owner, uptime/backup plan, cost ceiling | Not selected / not authorized |
| O2 Market data | Licensed FX provider, API entitlement, symbol coverage, SLA, rate limits and authenticated probe | Not connected |
| O3 News | Licensed news/calendar source, event timestamps, coverage and rights | Not connected |
| O4 Persistent services | Scheduler/worker, durable database, migrations, retry/recovery and restore drill | Local primitives only |
| O5 Control Center | Deployed HTTPS, MFA, production auth, RBAC, CSP, rate limits and security review | Local only |
| O6 Source health | Live adapter probes, stale/conflict tests, outage recovery and freshness alerts | Operator/local evidence only |
| O7 Broker account | Read-only authenticated demo snapshot and reconciliation | Not connected |
| O8 EA | MetaEditor compile, EX5 provenance, terminal/Strategy Tester and demo evidence | Not run / not evidenced |
| O9 Security | Threat review, secret rotation, penetration test, backup restore, independent audit | Incomplete |
| O10 Trading | Explicit separate owner approval after O1–O9; risk veto remains independent | Disabled / not authorized |

## Recommended rollout order

- **Stage 0 — Close code gaps:** finish order lifecycle/reconciliation, portfolio risk scope, transaction costs, state integrity and audit ledger. Keep execution disabled.
- **Stage 1 — Online research-only:** provision runtime and licensed market/news sources; ingest, journal, analyze and display. No broker account credentials and no order route.
- **Stage 2 — Read-only demo account:** connect account snapshots, reconcile broker state, validate account identity and freshness. Still no orders.
- **Stage 3 — Demo execution:** only after signed owner approval; separate demo-only keys/credentials, independent EA veto, kill switch and full order lifecycle tests.
- **Stage 4 — Production review:** independent security/risk review, operational drills and documented acceptance. Live trading requires a new explicit decision; it is not an automatic consequence of deployment.

## Decisions that cannot be inferred

The project owner must explicitly approve the runtime/provider/cost envelope before provisioning:
- Runtime/hosting provider and geographic region.
- Monthly cost ceiling and who owns billing.
- FX market-data and news/calendar vendors with the necessary redistribution/use rights.
- Whether a dedicated Windows MT5 runtime is provisioned for the EA.
- Whether account connection is read-only only (recommended for initial online stage).
- Data retention, backup region and incident-response ownership.

Until these decisions are approved, the safe action is to complete source-side remediation and prepare deployment manifests/runbooks without creating paid services, transmitting account data or claiming online operation.

## Current release posture

**NOT ONLINE / NOT PRODUCTION READY / NO LIVE ORDERS.**

Existing CI and unit tests are useful source-level evidence only. They do not prove a running service, live market data, broker connectivity, MT5 execution, uptime, profitability or production security.
