# MGX Structural Audit & Finalization Report

**Audit date:** 2026-12-05  
**Repository:** `hidooch980/forex-auto-trrea`  
**Audited branch:** `mgx/provider-batch-integrated-v1`  
**Audited commit:** `c3ae109ad041c4507b2dfb87317496f9a942652a`  
**Current PR:** [#34](https://github.com/hidooch980/forex-auto-trrea/pull/34) — open, Draft, not merged  
**Audit result:** Source and CI audit passed for the reviewed scope; production/operational acceptance is not established.

## 1. Executive outcome

The current MGX source stack has a coherent offline research foundation: GFIMAC evidence contracts, MIEDS research scanning, DST-safe session definitions, persistent source registry/health history, one integrated local SQLite store, verified local backup/restore, authenticated control-center source management, and provider-neutral batch validation/persistence/replay.

The latest provider-batch work is integrated into the canonical `MGXIntegratedStore`; the competing `MGXLocalStore` implementation from PR29–PR31 is not adopted as a second runtime or source of truth.

The reviewed PR #34 exact head has three successful pull-request CI workflows:
- Python checks — run `47487405300`, 41 steps, success.
- MGX Registry Tests — run `47487405244`, 7 steps, success.
- MGX Broker Intelligence Tests — run `47487405251`, 7 steps, success.

The Python suite log reports **499 tests passed**. Registry and Broker Intelligence workflow logs also report 499 tests passed. These are CI results, not a local MT5 terminal test or a production service verification.

## 2. Canonical component audit

| Domain | Canonical owner | Audit disposition | Important boundary |
|---|---|---|---|
| Global evidence and source fusion | `mgx/gfimac.py` | CI-tested contracts | No connected providers; evidence fusion is not a trade signal |
| Opportunity research | `mgx/mieds.py` | CI-tested scanner and gates | Research ranking only; no order instruction |
| Session calendar | `mgx/session_calendar.py` | CI-tested IANA/DST handling | Holiday inputs are caller-supplied; no official calendar feed or broker-clock mapping |
| Persistent source registry | `mgx/source_health.py` | CI-tested append-only revision/observation chain | Observations are supplied by an operator/caller, not automatic probes |
| Integrated persistence | `mgx/integrated_store.py` | CI-tested one-file integration | Two append-only chains share SQLite but are not a distributed/cross-domain transaction |
| Provider contracts | `mgx/provider_adapter.py` | CI-tested deterministic validation | No HTTP client, credentials, polling, scheduler or active adapter |
| Control-center source API | `apps/control_center/backend/app.py` | CI-tested authenticated routes | Local management API; no hosted deployment or live feed |
| Research decision policy | `mgx/financial_intelligence_architecture.py` | CI-tested policy gate | Produces human-review disposition only; never authorizes orders |
| Account/prop protection | `mgx/account_survival.py` | CI-tested guard contracts | No broker account snapshot or prop-firm API is connected |
| MT5 EA | `mt5/Experts/MGX_Risk_Manager.mq5` | Source safety checks in CI | No MetaEditor compile, Strategy Tester run, demo account test or device verification established here |

## 3. Data path and control boundaries

The implemented offline path is:

1. Admin registers a reviewed source revision.
2. An authorized caller supplies a normalized `ProviderBatch`.
3. Provider batch validation checks exact request identity, source revision, rights basis, coverage, category, market scope, timestamp ordering, quality, freshness, completeness and duplicate record IDs.
4. Only complete accepted batches are appended to the existing Phase 3 journal as `market_data_batch`.
5. Historical replay is bounded by the requested `as_of_utc` and the source revision known at that time.
6. Persisted records are passed through GFIMAC with the registry and health snapshot owned by the integrated store.
7. MIEDS uses the store-managed source-health map and caller-supplied session context when a session gate is required.
8. Risk/prop vetoes retain precedence. Research decisions remain human-review only.

### Verified safeguards

- Missing/unreviewed/disabled/stale/future/failed/conflicted evidence is not promoted as valid.
- Batch persistence does not create a source-health success observation and does not mark a provider connected.
- Later source revisions and later-recorded batches are excluded from historical replay.
- The journal rejects a recorded time earlier than batch receive or record processing time.
- The integrated backup verifier checks SQLite integrity, both journal chains and append-only triggers; restore does not overwrite an existing destination.
- The control API explicitly reports zero connected providers, no live data and no automatic provider checks.
- No BUY/SELL/order endpoint or live execution permission is introduced.

## 4. Pull-request and branch reconciliation

Snapshot obtained from GitHub during this audit:

| PR | State | Base → head | Audit note |
|---|---|---|---|
| #20 | Merged | main foundation | GFIMAC base is merged |
| #21 | Merged | GFIMAC → instrument registry | Instrument registry/replay work merged |
| #22 | Open Draft | main → session calendar | Same head commit as PR #23 |
| #23 | Open Draft | main → session calendar | Duplicate implementation/head of PR #22 |
| #24 | Open Draft | main → session/GFIMAC integration | Canonical session integration parent for PR #25 |
| #25 | Open Draft | #24 → source health | Persistent source-health registry |
| #26 | Closed, not merged | #24 → alternate source registry | Historical alternate implementation; do not treat as canonical |
| #27 | Open Draft | #25 → GFIMAC health gate | Separate GFIMAC gate branch |
| #28 | Open Draft | #25 → MIEDS health gate | MIEDS health gate; parent of PR #32 |
| #29 | Open Draft | #28 → local-store backup | Competing `MGXLocalStore` line |
| #30 | Open Draft | #29 → provider adapter contract | Competing local-store adapter line |
| #31 | Open Draft | #30 → provider batch persistence | Competing local-store batch line |
| #32 | Open Draft | #28 → integrated store/backup | Canonical one-file integrated store |
| #33 | Open Draft | #32 → control-center API | Source management API |
| #34 | Open Draft | #33 → provider batch integration | Canonical provider batch persistence/replay |

### Required owner-controlled PR actions

No PR was merged or closed during this audit. Before release, the repository owner must explicitly approve a PR disposition plan:
- Choose PR #24 → #25 → #28 → #32 → #33 → #34 as the candidate integration stack, after reviewing each base/head and required checks.
- Decide whether PR #27 contains any non-duplicated GFIMAC change worth porting into the chosen stack; do not merge parallel stacks blindly.
- Resolve duplicate PR #22/#23 by retaining one canonical record and closing/relabeling the duplicate only after verifying no unique commits.
- Keep PR #29–#31 as historical/alternate work unless a unique change is deliberately ported; do not merge their competing local store.
- PR #26 is closed and unmerged; retain as historical unless owner requests further reconciliation.
- Do not merge stacked PRs in arbitrary order. A parent merge changes the base assumptions and requires refreshed CI on each child.

## 5. Outstanding operational requirements

These are not code-only tasks and cannot honestly be marked complete by GitHub CI:

1. **Live data:** Select and approve real providers, legal rights, costs, coverage and credentials; implement provider-specific read-only adapters; test real timestamps, outages and rate limits.
2. **Continuous monitoring:** Choose a permitted always-on runtime/scheduler. GitHub Actions is CI, not a continuous market-data service.
3. **Credential security:** Add a reviewed secret-management model and least-privilege credentials before provider integration.
4. **Source-health automation:** A provider fetcher must produce verifiable health observations; manual operator reports must remain visibly distinct.
5. **Session correctness:** Add approved exchange/broker holiday sources and broker-server-time mapping for each venue.
6. **External resilience:** Add protected off-device backups, independent hash/checkpoint anchoring and scheduled restore drills.
7. **Identity and approval:** Add trusted identity, MFA, signed scoped approval, replay protection and independent veto identity before sensitive actions.
8. **Strategy validation:** Use licensed/trusted historical data, realistic spread/commission/swap/funding/slippage/impact, walk-forward and frozen out-of-sample tests, leakage controls and independent review.
9. **MT5 validation:** Compile the exact EA with MetaEditor, run Strategy Tester, demo-account, restart/reconnect and risk-limit tests; retain exact artifact hashes and logs.
10. **Production security:** Threat model, dependency/SBOM review, secret scan, API authorization/CSRF tests, backup restore drill and incident/kill-switch exercise.

## 6. Release gate

The current status is **CI-tested offline research foundation — not production-ready**.

Release blockers:
- Provider connected: **No**
- Live market data available: **No**
- Continuous monitor/scheduler: **No**
- Trusted MFA/signed approval workflow: **No**
- Off-device immutable backup/checkpoint: **No**
- Broker account connected: **No**
- MetaEditor/MT5 terminal tested: **No**
- Production verified: **No**
- Live execution enabled: **No**

The system must continue to fail closed. No performance, provider connectivity, execution capability or production readiness may be inferred from architecture documents or CI success.

## 7. Progress accounting method

Progress percentages are engineering estimates, not provider coverage or production certification. They must be reported after every subsequent code/documentation change. Planned role contracts, unconnected providers, untested runtime dependencies and live operations receive no completed-implementation credit.

For this audit snapshot, the overall MGX estimate remains **62%**. The project is substantially implemented as an offline research and governance foundation, while operational readiness remains low because the external runtime, live providers, broker/MT5 validation, trusted approvals and protected external recovery are not available.
